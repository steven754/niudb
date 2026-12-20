"""Run only in the disposable network created by tests/run.sh."""

import json, os, secrets, urllib.request, urllib.error

token = ""


def api(action, **data):
    req = urllib.request.Request(
        "http://127.0.0.1:18099/api",
        json.dumps(dict(action=action, **data)).encode(),
        {"Content-Type": "application/json", "X-NiuDB": "1", "Authorization": token},
    )
    with urllib.request.urlopen(req, timeout=90) as response:
        v = json.load(response)
    if isinstance(v, dict) and "error" in v:
        raise RuntimeError(action, v["error"])
    return v


token = api("login", user="admin", password=os.environ["ADMIN_PASSWORD"])["token"]
assert api("list") == []
lab = os.environ["LAB"]
for engine in ("mongo", "pg", "mysql"):
    port, user, db = {
        "mysql": (3306, "root", "mysql"),
        "pg": (5432, "postgres", "postgres"),
        "mongo": (27017, "root", "admin"),
    }[engine]
    id = "lab" + engine
    if not any(s["_id"] == id for s in api("list")):
        api(
            "add",
            id=id,
            engine=engine,
            host=engine,
            port=port,
            user=user,
            password=lab,
            db=db,
        )
    database = "test" + secrets.token_hex(4)
    username = "user" + secrets.token_hex(4)

    def op(a, **kwargs):
        print(engine, a, flush=True)
        return api(
            a,
            id=id,
            database=database,
            username=username,
            source="localhost",
            authDb=database,
            **kwargs,
        )

    op("overview")
    op("users")
    op("createDb")
    op("createUser", password=secrets.token_hex(10))
    op("changePassword", password=secrets.token_hex(10))
    if engine == "mongo":
        op("query", query='{"insert":"items","documents":[{"n":3}]}')
    else:
        op("query", query="create table items (n int)")
        op("query", query="insert into items values (3)")
    op("tables")
    op("ping")
    assert op("preview", table="items")[0]["n"] == 3
    assert op("importCsv", table="items", csv="n\n4", confirm=id)["inserted"] == 1
    assert len(op("preview", table="items")) == 2
    op("grant", role="write")
    op("privileges")
    op("revoke", role="write")
    op("dropUser", confirm=id)
    op("sessions")
    op("settings")
    file = op("backup")["file"]
    op("dropDb", confirm=id)
    if engine != "mongo":
        op("createDb")
    op("restore", file=file, confirm=id)
    assert (
        op(
            "query",
            query='{"find":"items"}'
            if engine == "mongo"
            else "select n from items order by n",
        )[0]["n"]
        == 3
    )
    op("dropDb", confirm=id)
    print("PASS", engine)
pw = secrets.token_hex(16)
api("member", id="viewer", password=pw, allowed=["labpg"])
token = api("login", user="viewer", password=pw)["token"]
assert [s["_id"] for s in api("list")] == ["labpg"]
try:
    api("query", id="labpg", query="select 1")
except urllib.error.HTTPError as e:
    assert e.code == 403
else:
    raise AssertionError("viewer ran a query")
