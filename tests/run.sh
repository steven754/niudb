#!/usr/bin/env bash
set -euo pipefail
export LAB=$(openssl rand -hex 18)
export ADMIN_PASSWORD=$(openssl rand -hex 20)
export MASTER_KEY=$(openssl rand -hex 32)
export META_URI="mongodb://root:$LAB@mongo:27017/niudb?authSource=admin"
net=niudb-lab-$(openssl rand -hex 6)
docker network create "$net"
trap 'docker rm -fv "$net-app" "$net-mongo" "$net-pg" "$net-mysql" >/dev/null 2>&1 || true; docker network rm "$net"' EXIT
docker run -d --network "$net" --network-alias mongo --name "$net-mongo" -e MONGO_INITDB_ROOT_USERNAME=root -e MONGO_INITDB_ROOT_PASSWORD="$LAB" mongo:8.0
docker run -d --network "$net" --network-alias pg --name "$net-pg" -e POSTGRES_PASSWORD="$LAB" postgres:17
docker run -d --network "$net" --network-alias mysql --name "$net-mysql" -e MYSQL_ROOT_PASSWORD="$LAB" mysql:8.4
docker run -d --network "$net" --name "$net-app" -e ADMIN_PASSWORD -e MASTER_KEY -e META_URI -p 127.0.0.1:18099:8099 "$1"
for i in {1..60}; do
  if docker exec "$net-app" python -c 'import socket;[socket.create_connection((h,p),2).close() for h,p in [("mysql",3306),("pg",5432),("mongo",27017)]]' 2>/dev/null; then break; fi
  sleep 2
done
python3 tests/integration.py
