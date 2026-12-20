"""Short-lived database adapters. Accept a single authenticated request on stdin."""

import datetime, hashlib, hmac, json, os, pathlib, re, secrets, sys, time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pymongo

P = json.load(sys.stdin)
A = P["action"]
actor = P.get("actor")
ident = P.get("id", "")
meta = pymongo.MongoClient(
    os.environ["META_URI"], serverSelectionTimeoutMS=5000
).get_default_database()
box = AESGCM(bytes.fromhex(os.environ["MASTER_KEY"]))
folder = pathlib.Path(os.getenv("BACKUPS", "backups"))
folder.mkdir(exist_ok=True)


class Invalid(Exception):
    pass


def check(ok, msg="参数不正确"):
    if not ok:
        raise Invalid(msg)


def name(x):
    check(
        isinstance(x, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,62}", x),
        "名称限英文、数字、点、下划线及短横线",
    )
    return x


def encrypt(data, context):
    nonce = secrets.token_bytes(12)
    return nonce + box.encrypt(nonce, data, context.encode())


def decrypt(data, context):
    return box.decrypt(data[:12], data[12:], context.encode())


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def audit(action, target, status):
    meta.audit.insert_one(
        dict(at=now(), actor=actor, action=action, target=target, status=status)
    )


def password():
    s = P.get("password", "")
    check(isinstance(s, str) and 12 <= len(s) <= 256, "密码长度 12–256")
    return s


def member_hash(s, salt):
    return hashlib.scrypt(s.encode(), salt=salt, n=16384, r=8, p=1)


def public(s):
    return {
        k: s[k]
        for k in (
            "_id",
            "engine",
            "host",
            "port",
            "user",
            "db",
            "tls",
            "managed",
            "version",
            "schedule",
            "lastBackup",
        )
        if k in s
    }


def client(s, db=None):
    engine = s["engine"]
    args = dict(
        host=s["host"], port=s["port"], password=decrypt(s["secret"], s["_id"]).decode()
    )
    if engine == "mongo":
        return pymongo.MongoClient(
            **args,
            username=s["user"],
            authSource=s["db"],
            tls=s["tls"],
            serverSelectionTimeoutMS=6000,
            socketTimeoutMS=120000,
            directConnection=True,
        )
    if engine == "pg":
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(
            **args,
            user=s["user"],
            dbname=db or s["db"],
            connect_timeout=6,
            autocommit=True,
            row_factory=dict_row,
            sslmode="verify-full" if s["tls"] else "disable",
            sslrootcert="system" if s["tls"] else None,
        )
    import pymysql, ssl

    return pymysql.connect(
        **args,
        user=s["user"],
        database=db or None,
        connect_timeout=6,
        read_timeout=90,
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
        ssl=ssl.create_default_context() if s["tls"] else None,
    )


def sql(c, q, args=None):
    with c.cursor() as cur:
        cur.execute(q, args)
        return (
            list(cur.fetchmany(500))
            if cur.description
            else [{"affected": cur.rowcount}]
        )


def version(s, c):
    return (
        c.server_info()["version"]
        if s["engine"] == "mongo"
        else sql(c, "SELECT version() AS v")[0]["v"]
    )


def operate(s):
    e = s["engine"]
    pg = e == "pg"
    mg = e == "mongo"
    db = P.get("database") or s["db"]
    if A in ("start", "stop", "restart", "logs"):
        return container(s, A)
    if A == "backups":
        return [
            {"file": x.name, "bytes": x.stat().st_size}
            for x in sorted((folder / ident).glob("*.ndb"), reverse=True)
        ]
    if A == "schedule":
        hours = int(P["hours"])
        keep = int(P["keep"])
        check(0 <= hours <= 8760 and 1 <= keep <= 365)
        meta.servers.update_one(
            {"_id": ident},
            {
                "$set": {
                    "schedule": dict(database=name(db), hours=hours, keep=keep),
                    "next": time.time() + hours * 3600,
                }
            },
        )
        return {}
    if A in ("backup", "restore"):
        return archive(s, name(db), A)
    c = client(
        s,
        db
        if not mg
        and A
        in (
            "query",
            "tables",
            "grant",
            "revoke",
            "privileges",
            "slow",
            "preview",
            "importCsv",
        )
        else None,
    )
    if A == "ping":
        return dict(version=version(s, c))
    if A in ("preview", "importCsv"):
        table = name(P["table"])
        if A == "preview":
            if mg:
                return list(c[db][table].find().limit(100))
            target = (
                ('"' + name(P.get("schema") or "public") + '"."' + table + '"')
                if pg
                else chr(96) + table + chr(96)
            )
            return sql(c, "SELECT * FROM " + target + " LIMIT 100")
        cols = P["batch"]["columns"]
        rows = P["batch"]["rows"]
        if mg:
            c[db][table].insert_many([dict(zip(cols, row)) for row in rows])
        else:
            q = '"' if pg else chr(96)
            target = (
                (q + name(P.get("schema") or "public") + q + "." if pg else "")
                + q
                + table
                + q
            )
            fields = ",".join(q + field + q for field in cols)
            stmt = (
                "INSERT INTO "
                + target
                + " ("
                + fields
                + ") VALUES ("
                + ",".join(["%s"] * len(cols))
                + ")"
            )
            if pg:
                c.autocommit = False
            else:
                c.begin()
            try:
                with c.cursor() as cur:
                    cur.executemany(stmt, rows)
                c.commit()
            except Exception:
                c.rollback()
                raise
        return {"inserted": len(rows)}
    if A == "overview":
        if mg:
            status = c.admin.command("serverStatus")
            return dict(
                databases=c.admin.command("listDatabases")["databases"],
                metrics=dict(
                    connections=status["connections"]["current"],
                    uptime=status["uptime"],
                    operations=status["opcounters"],
                ),
                version=version(s, c),
            )
        if pg:
            databases = sql(
                c,
                "SELECT datname AS name,pg_database_size(datname) AS bytes FROM pg_database WHERE NOT datistemplate",
            )
            metrics = sql(
                c,
                "SELECT sum(numbackends) AS connections,sum(xact_commit) AS commits,sum(xact_rollback) AS rollbacks,sum(deadlocks) AS deadlocks FROM pg_stat_database",
            )[0]
        else:
            databases = sql(
                c,
                "SELECT s.SCHEMA_NAME AS name,coalesce(sum(t.data_length+t.index_length),0) AS bytes FROM information_schema.schemata s LEFT JOIN information_schema.tables t ON s.SCHEMA_NAME=t.TABLE_SCHEMA GROUP BY s.SCHEMA_NAME",
            )
            metrics = {
                r["Variable_name"]: r["Value"]
                for r in sql(
                    c,
                    "SHOW GLOBAL STATUS WHERE Variable_name IN ('Uptime','Threads_connected','Questions','Slow_queries')",
                )
            }
        return dict(version=version(s, c), databases=databases, metrics=metrics)
    if A == "tables":
        if mg:
            return [dict(name=x) for x in c[db].list_collection_names()]
        return sql(
            c,
            "SELECT table_schema,table_name,table_type FROM information_schema.tables WHERE "
            + (
                "table_schema NOT IN ('information_schema','pg_catalog')"
                if pg
                else "table_schema=database()"
            ),
        )
    if A == "slow":
        if mg:
            return list(
                c[db]["system.profile"]
                .find(
                    {"millis": {"$gte": 100}}, {"ns": 1, "millis": 1, "op": 1, "ts": 1}
                )
                .sort("millis", -1)
                .limit(100)
            )
        if pg:
            check(
                sql(c, "SELECT to_regclass('pg_stat_statements') AS ext")[0]["ext"],
                "当前库没有启用 pg_stat_statements",
            )
            return sql(
                c,
                "SELECT calls,round(mean_exec_time::numeric,2) AS avg_ms,query FROM pg_stat_statements WHERE mean_exec_time>=100 ORDER BY mean_exec_time DESC LIMIT 100",
            )
        return sql(
            c,
            "SELECT SCHEMA_NAME,DIGEST_TEXT,COUNT_STAR,ROUND(AVG_TIMER_WAIT/1000000000,2) AS avg_ms FROM performance_schema.events_statements_summary_by_digest WHERE AVG_TIMER_WAIT>=100000000000 ORDER BY AVG_TIMER_WAIT DESC LIMIT 100",
        )
    if A == "settings":
        if mg:
            return [c.admin.command("getCmdLineOpts")["parsed"]]
        return sql(c, "SHOW ALL" if pg else "SHOW VARIABLES")
    if A == "sessions":
        if mg:
            return [
                {k: x.get(k) for k in ("opid", "client", "ns", "secs_running", "op")}
                for x in c.admin.command("currentOp")["inprog"]
            ][:500]
        return sql(
            c,
            "SELECT pid,usename,datname,state,client_addr,now()-query_start AS elapsed FROM pg_stat_activity"
            if pg
            else "SELECT ID,USER,HOST,DB,COMMAND,TIME,STATE FROM information_schema.processlist",
        )
    if A == "kill":
        pid = int(P["pid"])
        check(pid > 0)
        if mg:
            c.admin.command("killOp", 1, op=pid)
            return {}
        return sql(
            c, "SELECT pg_terminate_backend(%s)" % pid if pg else "KILL %d" % pid
        )
    if A == "users":
        if mg:
            return [
                {k: x[k] for k in ("user", "db", "roles")}
                for x in c.admin.command("usersInfo", {"forAllDBs": True})["users"]
            ]
        return sql(
            c,
            "SELECT rolname AS username,rolcanlogin,rolsuper,rolcreatedb,rolconnlimit FROM pg_roles ORDER BY 1"
            if pg
            else "SELECT User AS username,Host AS host,account_locked,plugin FROM mysql.user ORDER BY 1,2",
        )
    if A == "query":
        if mg:
            cmd = json.loads(P["query"])
            check(isinstance(cmd, dict))
            result = c[db].command(cmd)
            return result.get("cursor", {}).get("firstBatch", [result])
        return sql(c, P["query"])
    if A in ("createDb", "dropDb"):
        name(db)
        check(
            db.lower()
            not in (
                "mysql",
                "postgres",
                "admin",
                "local",
                "config",
                "template0",
                "template1",
                "sys",
                "information_schema",
                "performance_schema",
                "niudb",
            ),
            "禁止操作系统库",
        )
        if mg:
            if A == "createDb":
                c[db].create_collection("init")
            else:
                c.drop_database(db)
            return {}
        quote = '"' if pg else "`"
        return sql(
            c,
            ("CREATE" if A == "createDb" else "DROP")
            + " DATABASE "
            + quote
            + db
            + quote,
        )
    u = name(P["username"])
    name(db)
    check(
        A == "privileges"
        or u not in (s["user"], "root", "postgres", "niudb")
        and not u.startswith(("pg_", "mysql.")),
        "当前管理账号或内置账号受保护",
    )
    role = P.get("role", "read")
    check(role in ("read", "write", "owner"))
    if mg:
        auth = name(P.get("authDb") or db)
        roles = [
            dict(
                role={"read": "read", "write": "readWrite", "owner": "dbOwner"}[role],
                db=db,
            )
        ]
        if A == "privileges":
            return c[auth].command("usersInfo", u, showPrivileges=True)["users"]
        cmd = {
            "createUser": "createUser",
            "dropUser": "dropUser",
            "grant": "grantRolesToUser",
            "revoke": "revokeRolesFromUser",
            "changePassword": "updateUser",
        }[A]
        args = {}
        if A in ("createUser", "changePassword"):
            args["pwd"] = password()
        if A in ("createUser", "grant", "revoke"):
            args["roles"] = roles
        c[auth].command(cmd, u, **args)
        return {}
    if pg:
        from psycopg import sql as ps

        user = ps.Identifier(u)
        if A == "privileges":
            return sql(
                c,
                "SELECT table_schema,table_name,privilege_type FROM information_schema.role_table_grants WHERE grantee=%s",
                (u,),
            )
        if A == "dropUser":
            return sql(c, ps.SQL("DROP ROLE {}").format(user))
        if A in ("createUser", "changePassword"):
            prefix = (
                "CREATE ROLE {} LOGIN PASSWORD {}"
                if A == "createUser"
                else "ALTER ROLE {} PASSWORD {}"
            )
            return sql(c, ps.SQL(prefix).format(user, ps.Literal(password())))
        rights = {
            "read": "SELECT",
            "write": "SELECT,INSERT,UPDATE,DELETE",
            "owner": "ALL PRIVILEGES",
        }[role]
        with c.transaction():
            for priv, obj in [
                ("CONNECT", 'DATABASE "' + db + '"'),
                ("USAGE", "SCHEMA public"),
                (rights, "ALL TABLES IN SCHEMA public"),
                (
                    "SELECT" if role == "read" else "USAGE,SELECT",
                    "ALL SEQUENCES IN SCHEMA public",
                ),
            ]:
                sql(
                    c,
                    ps.SQL(
                        ("GRANT " + priv + " ON " + obj + " TO {}")
                        if A == "grant"
                        else ("REVOKE " + priv + " ON " + obj + " FROM {}")
                    ).format(user),
                )
        return {}
    host = P.get("source") or "localhost"
    check(re.fullmatch(r"[a-zA-Z0-9:.%_/-]{1,255}", host))
    account = c.escape(u) + "@" + c.escape(host)
    if A == "privileges":
        return sql(c, "SHOW GRANTS FOR " + account)
    if A == "dropUser":
        return sql(c, "DROP USER " + account)
    if A in ("createUser", "changePassword"):
        return sql(
            c,
            ("CREATE" if A == "createUser" else "ALTER")
            + " USER "
            + account
            + " IDENTIFIED BY "
            + c.escape(password()),
        )
    rights = {
        "read": "SELECT, SHOW VIEW",
        "write": "SELECT, SHOW VIEW, INSERT, UPDATE, DELETE",
        "owner": "ALL PRIVILEGES",
    }[role]
    if "_" in db:
        partial = sql(c, "SHOW VARIABLES LIKE 'partial\\_revokes'")
        if not partial or partial[0]["Value"] != "ON":
            db = db.replace("_", chr(92) + "_")
    return sql(
        c,
        ("GRANT " if A == "grant" else "REVOKE ")
        + rights
        + " ON `"
        + db
        + "`.* "
        + ("TO " if A == "grant" else "FROM ")
        + account,
    )


def archive(s, db, action):
    import subprocess, tempfile, bson

    key = s["_id"]
    path = folder / name(key)
    path.mkdir(exist_ok=True)
    restore = action == "restore"
    if restore:
        filename = P["file"]
        check(re.fullmatch("[0-9]+[.]ndb", filename))
        payload = decrypt((path / filename).read_bytes(), key + ":" + db)
    else:
        filename = str(time.time_ns()) + ".ndb"
    e = s["engine"]
    pw = decrypt(s["secret"], key).decode()
    if e == "mongo":
        database = client(s)[db]
        if restore:
            check(not database.list_collection_names(), "只允许恢复到同名空库")
            for obj in bson.decode_iter(payload):
                collection = database.create_collection(obj["name"])
                if obj["docs"]:
                    collection.insert_many(obj["docs"])
                for i in obj["indexes"]:
                    if i["name"] != "_id_":
                        fields = list(i.pop("key").items())
                        i.pop("v", None)
                        i.pop("ns", None)
                        collection.create_index(fields, **i)
        else:
            payload = b"".join(
                bson.encode(
                    dict(
                        name=n,
                        docs=list(database[n].find()),
                        indexes=list(database[n].list_indexes()),
                    )
                )
                for n in database.list_collection_names()
            )
    else:
        check(not db.startswith("-"))
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": os.environ["PATH"], "HOME": tmp, "LC_ALL": "C"}
            if e == "pg":
                env.update(
                    PGPASSWORD=pw, PGSSLMODE="verify-full" if s["tls"] else "disable"
                )
                if s["tls"]:
                    env["PGSSLROOTCERT"] = "system"
                cmd = (
                    [
                        "pg_restore",
                        "--no-owner",
                        "--exit-on-error",
                        "--single-transaction",
                    ]
                    if restore
                    else ["pg_dump", "-Fc", "--no-owner"]
                ) + ["-h", s["host"], "-p", str(s["port"]), "-U", s["user"], "-d", db]
            else:
                env["MYSQL_PWD"] = pw
                cmd = (
                    (
                        ["mariadb", "--binary-mode", "--local-infile=0"]
                        if restore
                        else [
                            "mariadb-dump",
                            "--single-transaction",
                            "--quick",
                            "--skip-add-drop-table",
                            "--no-tablespaces",
                        ]
                    )
                    + [
                        "--protocol=TCP",
                        "--host=" + s["host"],
                        "--port=" + str(s["port"]),
                        "--user=" + s["user"],
                    ]
                    + (
                        ["--ssl", "--ssl-verify-server-cert"]
                        if s["tls"]
                        else ["--skip-ssl"]
                    )
                    + [db]
                )
            result = subprocess.run(
                cmd,
                env=env,
                input=payload if restore else b"",
                capture_output=True,
                timeout=780,
            )
            check(
                result.returncode == 0,
                "备份工具执行失败，请检查数据库版本、目标库及权限",
            )
            payload = result.stdout
    if not restore:
        tmp = path / (filename + ".tmp")
        tmp.write_bytes(encrypt(payload, key + ":" + db))
        tmp.rename(path / filename)
        meta.servers.update_one({"_id": key}, {"$set": {"lastBackup": now()}})
        return {"file": filename, "bytes": len(payload)}
    return {}


def container(s, op):
    check(os.environ.get("ENABLE_DOCKER") == "1", "托管未启用，需配置独立 Docker 引擎")
    import docker

    d = docker.from_env()
    key = name(s["_id"])
    label = "niudb.service"
    if op == "host":
        e = s["engine"]
        image, env, vol, port = {
            "mysql": ("mysql:8.4", "MYSQL_ROOT_PASSWORD", "/var/lib/mysql", 3306),
            "pg": (
                "postgres:17",
                "POSTGRES_PASSWORD",
                "/var/lib/postgresql/data",
                5432,
            ),
            "mongo": ("mongo:8.0", "MONGO_INITDB_ROOT_PASSWORD", "/data/db", 27017),
        }[e]
        network = os.environ["MANAGED_NETWORK"]
        hostname = "niudb-" + secrets.token_hex(8)
        variables = {env: password()}
        if e == "mongo":
            variables["MONGO_INITDB_ROOT_USERNAME"] = "root"
        obj = d.containers.run(
            image,
            name=hostname,
            labels={label: key},
            environment=variables,
            volumes={hostname + "-data": {"bind": vol, "mode": "rw"}},
            network=network,
            restart_policy={"Name": "unless-stopped"},
            detach=True,
        )
        return dict(
            host=hostname,
            port=port,
            user="postgres" if e == "pg" else "root",
            managed=obj.id,
            tls=False,
            db={"pg": "postgres", "mysql": "mysql", "mongo": "admin"}[e],
        )
    check(s.get("managed"), "外部实例没有托管权限")
    obj = d.containers.get(s["managed"])
    check(obj.labels.get(label) == key)
    if op == "logs":
        return {"logs": obj.logs(tail=100).decode(errors="replace")}
    getattr(obj, op)()
    return {}


def handle():
    if A == "authenticate":
        u = meta.members.find_one({"_id": name(P["user"])})
        return dict(
            valid=bool(
                u
                and hmac.compare_digest(
                    u["hash"], member_hash(P["password"], u["salt"])
                )
            )
        )
    if A == "tick":
        for s in meta.servers.find(
            {"next": {"$lte": time.time()}, "schedule.hours": {"$gt": 0}}
        ):
            key = s["_id"]
            plan = s["schedule"]
            if not meta.servers.update_one(
                {"_id": key, "next": s["next"]},
                {"$set": {"next": time.time() + 3600 * plan["hours"]}},
            ).modified_count:
                continue
            try:
                archive(s, plan["database"], "backup")
                for x in sorted((folder / key).glob("*.ndb"), reverse=True)[
                    plan["keep"] :
                ]:
                    x.unlink()
                audit("scheduledBackup", key, "ok")
            except Exception:
                audit("scheduledBackup", key, "failed")
        return {}
    admin = actor == "admin"
    allowed = (
        []
        if admin
        else (meta.members.find_one({"_id": name(actor)}) or {}).get("allowed", [])
    )
    if A == "list":
        return [public(s) for s in meta.servers.find() if admin or s["_id"] in allowed]
    name(ident)
    check(admin or (ident in allowed and A in ("overview", "tables")), "无权限")
    if A == "audit":
        return list(meta.audit.find({}, {"_id": 0}).sort("_id", -1).limit(200))
    if A == "members":
        return list(meta.members.find({}, {"_id": 1, "allowed": 1}))
    if A in ("member", "removeMember"):
        check(ident not in ("admin", "scheduler"))
        if A == "member":
            salt = secrets.token_bytes(16)
            meta.members.replace_one(
                {"_id": ident},
                dict(
                    salt=salt,
                    hash=member_hash(password(), salt),
                    allowed=[name(i) for i in P["allowed"]],
                ),
                upsert=True,
            )
        else:
            meta.members.delete_one({"_id": ident})
        return {}
    old = meta.servers.find_one({"_id": ident})
    if A in ("add", "edit", "host"):
        check((A == "edit") == bool(old), "服务名已存在或不存在")
        check(not old or not old.get("managed"), "托管实例不可更改连接地址")
        e = P["engine"]
        check(e in ("mysql", "pg", "mongo"))
        pw = P.get("password")
        check(isinstance(pw, str) and pw, "需要填写连接密码")
        s = dict(_id=ident, engine=e, secret=encrypt(pw.encode(), ident))
        if A == "host":
            s.update(container(s, "host"))
            s["version"] = "初始化中"
        else:
            host = P["host"]
            check(
                isinstance(host, str)
                and re.fullmatch("[a-zA-Z0-9_.:-]+", host)
                and not host.startswith("-")
            )
            s.update(
                host=host,
                port=int(P["port"]),
                user=name(P["user"]),
                db=name(P["db"]),
                tls=P.get("tls") is True,
            )
            s["version"] = version(s, client(s))
        if old:
            meta.servers.replace_one({"_id": ident}, s)
        else:
            meta.servers.insert_one(s)
        return public(s)
    check(old, "找不到实例")
    if A == "remove":
        check(not old.get("managed"), "请先在 Docker 中处理托管容器与数据卷")
        meta.members.update_many({}, {"$pull": {"allowed": ident}})
        meta.servers.delete_one({"_id": ident})
        return {}
    return operate(old)


try:
    result = handle()
    if (
        actor
        and A != "ping"
        and A
        not in (
            "list",
            "tick",
            "audit",
            "overview",
            "tables",
            "backups",
            "members",
        )
    ):
        audit(A, ident, "ok")
    print(json.dumps(result, default=str, ensure_ascii=False))
except Exception as exc:
    try:
        if actor and A != "tick":
            audit(A, ident if isinstance(ident, str) else "?", "failed")
    except Exception:
        pass
    print(
        json.dumps(
            {
                "error": str(exc)
                if isinstance(exc, Invalid)
                else "操作失败，请核对参数、连接和权限 (" + type(exc).__name__ + ")"
            }
        )
    )
