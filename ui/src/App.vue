<script setup lang="ts">
import {
  ref,
  computed,
  onMounted,
  onBeforeUnmount,
  defineAsyncComponent,
} from "vue";
import { MessagePlugin as msg } from "tdesign-vue-next";
import {
  ServerIcon,
  UsergroupIcon,
  FileIcon,
  LogoutIcon,
  RefreshIcon,
  PlusIcon,
  ChevronRightIcon,
} from "tdesign-icons-vue-next";
const Trend = defineAsyncComponent(() => import("./Trend.vue"));
const trend = ref<{ time: string; count: number }[]>([]),
  live = ref(false),
  hosting = ref(false),
  previewName = ref("");
const liveStatus = ref<Record<string, string>>({});
let timer: number;
function sample(v: any) {
  const count = Number(v.metrics.connections ?? v.metrics.Threads_connected);
  if (Number.isFinite(count))
    trend.value = [
      ...trend.value.slice(-59),
      {
        time: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        count,
      },
    ];
}
async function monitor() {
  if (!live.value || tab.value !== "概览" || !current.value._id || busy.value)
    return;
  const id = current.value._id;
  try {
    const v = await request("overview");
    if (id === current.value._id && tab.value === "概览") {
      info.value = v;
      rows.value = v.databases;
      sample(v);
    }
  } catch {
    live.value = false;
  }
}
async function probe() {
  for (const s of selected.value) {
    if (current.value._id || page.value !== "数据库服务") break;
    try {
      liveStatus.value[s._id] = "检测中";
      await request("ping", { id: s._id });
      liveStatus.value[s._id] = "已连接";
    } catch {
      liveStatus.value[s._id] = "不可用";
    }
  }
}
function exportCSV() {
  const cell = (v: any) => {
    let s =
      typeof v === "object" && v !== null ? JSON.stringify(v) : String(v ?? "");
    if (typeof v === "string" && /^[\s]*[=+@\-]/.test(s)) s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  };
  const data = [
    cols.value,
    ...visible.value.map((r) => cols.value.map((k) => r[k])),
  ]
    .map((row) => row.map(cell).join(","))
    .join("\r\n");
  const url = URL.createObjectURL(
    new Blob(["\uFEFF" + data], { type: "text/csv;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "export.csv";
  a.click();
  URL.revokeObjectURL(url);
}
function targetOf(row: any) {
  return {
    table: row.table_name || row.TABLE_NAME || row.name,
    schema: row.table_schema || row.TABLE_SCHEMA || "public",
  };
}
async function preview(row: any) {
  const target = targetOf(row),
    id = current.value._id,
    database = db.value;
  const v = await request("preview", target);
  if (
    id !== current.value._id ||
    database !== db.value ||
    tab.value !== "数据库与表"
  )
    return;
  rows.value = v;
  previewName.value = target.table;
  filter.value = "";
}
async function importFile(e: any) {
  const file = e.target.files?.[0];
  e.target.value = "";
  if (!file) return;
  if (file.size > 6 * 1024 * 1024) return msg.error("请选择 6 MB 以内的 CSV");
  form.value.csv = await file.text();
}

const token = ref(sessionStorage.token || ""),
  user = ref(sessionStorage.user || "admin"),
  pass = ref("");
const admin = computed(() => user.value === "admin");
const services = ref<any[]>([]),
  current = ref<any>({}),
  page = ref("数据库服务"),
  tab = ref("概览"),
  busy = ref(0),
  drawer = ref(""),
  form = ref<any>({}),
  filter = ref(""),
  db = ref(""),
  query = ref(""),
  rows = ref<any[]>([]),
  info = ref<any>({}),
  error = ref(""),
  engine = ref("全部");
const engines: any = { mysql: "MySQL", pg: "PostgreSQL", mongo: "MongoDB" };
const defaults: any = {
  mysql: [3306, "root", "mysql"],
  pg: [5432, "postgres", "postgres"],
  mongo: [27017, "root", "admin"],
};
const tabs = computed(() =>
  admin.value
    ? [
        "概览",
        "数据库与表",
        "用户权限",
        "工作台",
        "备份恢复",
        "连接监控",
        "慢查询",
        "参数",
        ...(current.value.managed ? ["容器"] : []),
      ]
    : ["概览", "数据库与表"],
);
const menu = computed(() =>
  admin.value ? ["数据库服务", "平台成员", "操作日志"] : ["数据库服务"],
);
const selected = computed(() =>
  services.value.filter(
    (s) =>
      (engine.value === "全部" || engine.value === s.engine) &&
      [s._id, s.host, s.user]
        .join(" ")
        .toLowerCase()
        .includes(filter.value.toLowerCase()),
  ),
);
const cols = computed(() => [
  ...new Set(rows.value.flatMap((r) => Object.keys(r))),
]);
const visible = computed(() =>
  rows.value.filter((r) =>
    JSON.stringify(r).toLowerCase().includes(filter.value.toLowerCase()),
  ),
);
const labels: any = {
  add: "连接已有数据库",
  edit: "编辑连接",
  host: "创建托管实例",
  createUser: "创建用户",
  changePassword: "重置密码",
  grant: "授权",
  revoke: "撤销权限",
  privileges: "查看授权",
  dropUser: "删除用户",
  createDb: "新建数据库",
  dropDb: "删除数据库",
  remove: "移除连接",
  restore: "恢复备份",
  schedule: "定时备份",
  member: "新增或更新只读成员",
  removeMember: "删除成员",
  kill: "断开连接",
  restart: "重启实例",
  stop: "停止实例",
  start: "启动实例",
  backup: "立即备份",
  importCsv: "导入 CSV",
};
const dangerous = [
  "dropUser",
  "dropDb",
  "remove",
  "restore",
  "importCsv",
  "removeMember",
  "kill",
  "restart",
  "stop",
];
const account = [
  "createUser",
  "changePassword",
  "grant",
  "revoke",
  "dropUser",
  "privileges",
];
function reset() {
  token.value = "";
  sessionStorage.clear();
  current.value = {};
  rows.value = [];
  page.value = "数据库服务";
  drawer.value = "";
  services.value = [];
  info.value = {};
  form.value = {};
  query.value = "";
}
async function request(action: string, data: any = {}) {
  busy.value++;
  try {
    const r = await fetch("/api", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: token.value,
        "X-NiuDB": "1",
      },
      body: JSON.stringify({
        id: current.value._id || "platform",
        database: db.value,
        ...data,
        action,
      }),
    });
    if (r.status === 401) reset();
    const v = await r.json();
    if (!r.ok || v.error) throw Error(v.error || "请求失败");
    return v;
  } catch (e: any) {
    error.value = e.message;
    msg.error(e.message);
    throw e;
  } finally {
    busy.value--;
  }
}
async function login() {
  const v = await request("login", { user: user.value, password: pass.value });
  pass.value = "";
  sessionStorage.token = token.value = v.token;
  sessionStorage.user = v.user;
  await home();
}
async function home(p = "数据库服务") {
  current.value = {};
  live.value = false;
  previewName.value = "";
  page.value = p;
  if (admin.value) hosting.value = (await request("features")).hosting;
  rows.value = [];
  filter.value = "";
  error.value = "";
  query.value = "";
  services.value = await request("list");
  if (p !== "数据库服务")
    rows.value = await request(p === "平台成员" ? "members" : "audit");
}
async function openService(s: any) {
  live.value = false;
  trend.value = [];
  current.value = s;
  db.value = s.db;
  info.value = {};
  query.value = s.engine === "mongo" ? '{"ping": 1}' : "SELECT 1";
  await view("概览");
}
async function view(t = tab.value) {
  previewName.value = "";
  tab.value = t;
  filter.value = "";
  error.value = "";
  rows.value = [];
  const actions: any = {
    数据库与表: "tables",
    用户权限: "users",
    备份恢复: "backups",
    连接监控: "sessions",
    慢查询: "slow",
    参数: "settings",
    容器: "logs",
  };
  if (t === "概览") {
    info.value = {};
    info.value = await request("overview");
    rows.value = info.value.databases;
    sample(info.value);
  } else if (actions[t]) {
    const v = await request(actions[t]);
    rows.value = Array.isArray(v) ? v : [v];
  }
}
function choose() {
  let f = form.value;
  [f.port, f.user, f.db] = defaults[f.engine];
}
function open(a: string, row: any = {}) {
  const s = current.value;
  form.value = {
    id: s._id || "",
    engine: s.engine || "mysql",
    host: s.host || "",
    tls: !!s.tls,
    username: row.username || row.user || "",
    source: row.host || "localhost",
    authDb: row.db || db.value,
    database: db.value,
    role: "read",
    allowed: [],
    ...targetOf(row),
    file: row.file,
    pid: row.pid || row.ID || row.opid,
    hours: s.schedule?.hours ?? 24,
    keep: s.schedule?.keep ?? 7,
  };
  if (a === "removeMember") form.value.id = row._id;
  choose();
  if (a === "edit")
    Object.assign(form.value, { port: s.port, user: s.user, db: s.db });
  drawer.value = a;
}
async function submit() {
  const a = drawer.value,
    f = { ...form.value };
  const v = await request(a, f);
  drawer.value = "";
  form.value = {};
  msg.success("操作完成");
  if (a === "privileges") {
    rows.value = v;
    return;
  }
  if (["add", "edit", "remove", "host", "member", "removeMember"].includes(a))
    await home(page.value);
  else if (a === "schedule") {
    services.value = await request("list");
    current.value = services.value.find((s) => s._id === current.value._id);
    await view();
  } else if (a === "dropDb" || a === "createDb") {
    db.value = current.value.db;
    await view("概览");
  } else await view();
}
async function run() {
  if (
    !confirm(
      "将以 " +
        current.value.user +
        " 身份在 " +
        current.value._id +
        " / " +
        db.value +
        " 执行，写入可能不可撤销。确认执行？",
    )
  )
    return;
  rows.value = [];
  error.value = "";
  const v = await request("query", { query: query.value });
  rows.value = Array.isArray(v) ? v : [v];
}
function download() {
  let u = URL.createObjectURL(
    new Blob([JSON.stringify(rows.value, null, 2)], {
      type: "application/json",
    }),
  );
  let a = document.createElement("a");
  a.href = u;
  a.download = "result.json";
  a.click();
  URL.revokeObjectURL(u);
}
onMounted(() => {
  timer = window.setInterval(monitor, 15000);
  if (token.value) home();
});
onBeforeUnmount(() => clearInterval(timer));
</script>
<template>
  <div v-if="!token" class="login">
    <form class="card" @submit.prevent="login">
      <div class="brand"><b>N</b>NiuDB</div>
      <h1>登录数据库控制台</h1>
      <label>平台账号<t-input v-model="user" /></label
      ><label>密码<t-input v-model="pass" type="password" /></label
      ><t-button type="submit" block :loading="!!busy">登录</t-button>
    </form>
  </div>
  <div v-else class="shell">
    <aside>
      <div class="brand"><b>N</b>NiuDB</div>
      <small>工作空间</small
      ><button
        v-for="(p, i) in menu"
        :class="{ active: page === p }"
        @click="home(p)"
      >
        <component :is="[ServerIcon, UsergroupIcon, FileIcon][i]" />{{
          p
        }}</button
      ><button class="logout" @click="request('logout').finally(reset)">
        <LogoutIcon />退出登录
      </button>
    </aside>
    <main>
      <header>
        {{ page }}
        <template v-if="current._id"
          ><ChevronRightIcon /> {{ current._id }}</template
        ><span class="spacer"></span><t-loading v-if="busy" size="small" /><b
          class="avatar"
          >{{ user[0] }}</b
        >{{ user }}
      </header>
      <section>
        <div class="bar">
          <h1>{{ current._id || page }}</h1>
          <t-tag v-if="current.engine" variant="light" theme="primary">{{
            engines[current.engine]
          }}</t-tag><span class="spacer"></span>
          <t-button variant="outline" @click="current._id ? view() : home(page)"
            ><RefreshIcon /> 刷新</t-button
          >
          <template v-if="admin">
            <template v-if="!current._id && page === '数据库服务'"
              ><t-button v-if="hosting" variant="outline" @click="open('host')"
                >创建托管实例</t-button
              ><t-button @click="open('add')"
                ><PlusIcon />连接已有</t-button
              ></template
            >
            <t-button v-if="page === '平台成员'" @click="open('member')"
              >新增或更新成员</t-button
            >
            <template v-if="current._id && !current.managed"
              ><t-button variant="outline" @click="open('edit')"
                >编辑连接</t-button
              ><t-button variant="text" theme="danger" @click="open('remove')"
                >移除</t-button
              ></template
            >
          </template>
        </div>
        <p v-if="error" class="error">{{ error }}</p>
        <template v-if="!current._id && page === '数据库服务'">
          <div class="stats">
            <button
              v-for="(v, k) in { all: '全部', ...engines }"
              class="card"
              :class="{ chosen: engine === (k === 'all' ? '全部' : k) }"
              @click="engine = k === 'all' ? '全部' : k"
            >
              {{ v
              }}<strong>{{
                services.filter((s) => k === "all" || s.engine === k).length
              }}</strong>
            </button>
          </div>
          <div class="bar">
            <h3>实例列表</h3>
            <t-button
              v-if="admin && services.length"
              variant="text"
              @click="probe"
              >检测连接</t-button
            >
            <span class="spacer"></span
            ><t-input
              class="filter"
              v-model="filter"
              placeholder="搜索服务名、地址或账号"
              clearable
            />
          </div>
          <div class="card scroll">
            <table>
              <thead>
                <tr>
                  <th>服务名称</th>
                  <th>连接地址</th>
                  <th>管理账号</th>
                  <th v-if="admin">状态</th>
                  <th>类型</th>
                  <th>传输</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="s in selected">
                  <td>
                    <b>{{ s._id }}</b><small
                      >{{ engines[s.engine] }} ·
                      {{ s.version.split(" ").slice(0, 2).join(" ") }}</small
                    >
                  </td>
                  <td>{{ s.host }}:{{ s.port }}</td>
                  <td>{{ s.user }}</td>
                  <td v-if="admin">{{ liveStatus[s._id] || "未检测" }}</td>
                  <td>{{ s.managed ? "托管" : "外部连接" }}</td>
                  <td>{{ s.tls ? "TLS" : "未加密" }}</td>
                  <td>
                    <t-button variant="text" @click="openService(s)"
                      >管理 <ChevronRightIcon
                    /></t-button>
                  </td>
                </tr>
              </tbody>
            </table>
            <p class="empty" v-if="!selected.length">暂无匹配的数据库服务</p>
          </div></template
        >
        <template v-else>
          <template v-if="current._id">
            <p>
              {{ current.user }} @ {{ current.host }}:{{ current.port }} ·
              {{ current.tls ? "TLS" : "未加密" }} ·
              {{ current.managed ? "托管" : "外部连接" }}
            </p>
            <nav>
              <button
                v-for="t in tabs"
                :class="{ on: tab === t }"
                @click="view(t)"
              >
                {{ t }}
              </button>
            </nav>
            <div v-if="tab === '概览' && trend.length">
              <div class="bar">每 15 秒刷新 <t-switch v-model="live" /></div>
              <Trend :points="trend" />
            </div>
            <div class="stats" v-if="tab === '概览'">
              <div class="card" v-for="(v, k) in info.metrics">
                {{ k }}<strong>{{ v }}</strong>
              </div>
            </div>
            <div class="bar">
              <template
                v-if="
                  [
                    '数据库与表',
                    '工作台',
                    '备份恢复',
                    '用户权限',
                    '慢查询',
                  ].includes(tab)
                "
                ><span>目标库</span
                ><select v-model="db" @change="view()">
                  <option
                    v-for="n in new Set([
                      current.db,
                      ...(info.databases || []).map((d: any) => d.name),
                    ])"
                  >
                    {{ n }}
                  </option>
                </select></template
              >
              <template v-if="admin">
                <template v-if="tab === '数据库与表'"
                  ><t-button @click="open('createDb')">新建数据库</t-button
                  ><t-button
                    theme="danger"
                    variant="outline"
                    @click="open('dropDb')"
                    >删除当前库</t-button
                  ></template
                >
                <t-button v-if="tab === '用户权限'" @click="open('createUser')"
                  >新建用户</t-button
                >
                <template v-if="tab === '备份恢复'"
                  ><t-button @click="open('backup')">立即备份</t-button
                  ><t-button variant="outline" @click="open('schedule')"
                    >定时备份</t-button
                  ><span>{{
                    current.schedule?.hours
                      ? current.schedule.database +
                        " 每 " +
                        current.schedule.hours +
                        " 小时"
                      : "未启用定时备份"
                  }}</span></template
                >
                <template v-if="tab === '容器'"
                  ><t-button
                    v-for="a in ['start', 'restart', 'stop']"
                    @click="open(a)"
                    >{{ labels[a] }}</t-button
                  ></template
                >
              </template>
            </div>
            <template v-if="tab === '工作台'">
              <textarea spellcheck="false" v-model="query"></textarea>
              <div class="bar">
                <t-button @click="run" :loading="!!busy">执行</t-button
                ><input
                  type="file"
                  accept=".sql,.json"
                  @change="
                    async (e: any) => (query = await e.target.files[0].text())
                  "
                /><t-button variant="outline" @click="download"
                  >导出结果 JSON</t-button
                >
              </div></template
            >
          </template>
          <div class="bar">
            <h3>{{ visible.length }} 条记录</h3>
            <template v-if="previewName"
              ><span>{{ previewName }} · 前 100 行</span
              ><t-button variant="outline" @click="view()"
                >返回表列表</t-button
              ></template
            >
            <t-button
              v-if="admin && visible.length"
              variant="outline"
              @click="exportCSV"
              >导出 CSV</t-button
            >
            <span class="spacer"></span
            ><t-input
              class="filter"
              v-model="filter"
              placeholder="筛选当前结果"
              clearable
            />
          </div>
          <div class="card scroll">
            <table>
              <thead>
                <tr>
                  <th v-for="k in cols">{{ k }}</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in visible">
                  <td v-for="k in cols">{{ r[k] }}</td>
                  <td>
                    <t-button
                      v-if="page === '平台成员'"
                      variant="text"
                      @click="open('removeMember', r)"
                      >删除成员</t-button
                    >
                    <template v-if="current._id && admin">
                      <template v-if="tab === '数据库与表' && !previewName"
                        ><t-button variant="text" @click="preview(r)"
                          >预览</t-button
                        ><t-button variant="text" @click="open('importCsv', r)"
                          >导入 CSV</t-button
                        ></template
                      >
                      <template
                        v-if="tab === '用户权限' && (r.username || r.user)"
                        ><t-button
                          variant="text"
                          size="small"
                          v-for="a in [
                            'privileges',
                            'grant',
                            'revoke',
                            'changePassword',
                            'dropUser',
                          ]"
                          @click="open(a, r)"
                          >{{ labels[a] }}</t-button
                        ></template
                      >
                      <t-button
                        v-if="tab === '备份恢复'"
                        variant="text"
                        @click="open('restore', r)"
                        >恢复</t-button
                      >
                      <t-button
                        v-if="tab === '连接监控'"
                        variant="text"
                        @click="open('kill', r)"
                        >断开</t-button
                      >
                    </template>
                  </td>
                </tr>
              </tbody>
            </table>
            <p class="empty" v-if="!visible.length">
              {{ busy ? "正在读取…" : "暂无数据" }}
            </p>
          </div>
        </template>
      </section>
    </main>
    <t-drawer
      :visible="!!drawer"
      :header="labels[drawer]"
      size="min(480px,100vw)"
      :footer="false"
      @close="drawer = ''"
    >
      <form v-if="drawer" @submit.prevent="submit">
        <template v-if="drawer === 'importCsv'"
          ><h3>追加到 {{ form.table }}</h3>
          <p>
            选择 UTF-8 文件，首行必须为列名，最多一万行。按文本读取，MongoDB
            部分写入时不会回滚。
          </p>
          <input type="file" accept=".csv" @change="importFile"
        /></template>
        <template v-if="['add', 'edit', 'host'].includes(drawer)">
          <label
            >服务名称<t-input v-model="form.id" :disabled="drawer === 'edit'"
          /></label>
          <label
            >数据库类型<select v-model="form.engine" @change="choose">
              <option v-for="(v, k) in engines" :value="k">{{ v }}</option>
            </select></label
          >
          <template v-if="drawer !== 'host'">
            <label>地址<t-input v-model="form.host" /></label
            ><label>端口<input type="number" v-model="form.port" /></label
            ><label>管理账号<t-input v-model="form.user" /></label
            ><label>默认库 / 认证库<t-input v-model="form.db" /></label
            ><label
              >校验证书并启用 TLS <t-switch v-model="form.tls"
            /></label> </template
        ></template>
        <template v-if="account.includes(drawer)"
          ><label>用户名<t-input v-model="form.username" /></label
          ><label v-if="current.engine === 'mysql'"
            >来源 Host<t-input v-model="form.source" /></label
          ><label v-if="current.engine === 'mongo'"
            >认证库<t-input v-model="form.authDb"
          /></label>
          <label
            v-if="
              ['grant', 'revoke'].includes(drawer) ||
              (drawer === 'createUser' && current.engine === 'mongo')
            "
            >授权范围 · {{ db
            }}<select v-model="form.role">
              <option value="read">只读</option>
              <option value="write">读写</option>
              <option value="owner">库级管理</option>
            </select></label
          ></template
        >
        <template v-if="drawer === 'member'"
          ><label
            >用户名（同名将重设密码及授权）<t-input v-model="form.id" /></label
          ><label v-for="s in services"
            ><input type="checkbox" :value="s._id" v-model="form.allowed" />
            {{ s._id }}</label
          ></template
        >
        <label
          v-if="
            [
              'add',
              'edit',
              'host',
              'createUser',
              'changePassword',
              'member',
            ].includes(drawer)
          "
          >密码<t-input type="password" v-model="form.password"
        /></label>
        <label v-if="drawer === 'createDb'"
          >数据库名称<t-input v-model="form.database"
        /></label>
        <template v-if="drawer === 'schedule'"
          ><label
            >间隔小时（0 关闭）<input
              type="number"
              v-model="form.hours" /></label
          ><label
            >保留份数（包含手动备份）<input
              type="number"
              v-model="form.keep" /></label
        ></template>
        <p v-if="current._id">
          实例 {{ current._id }} · 库 {{ form.database }} {{ form.file }}
          {{ form.pid }}
        </p>
        <label v-if="dangerous.includes(drawer)" class="error"
          >请核对操作，输入 {{ form.id }} 确认<t-input v-model="form.confirm"
        /></label>
        <t-button block type="submit" :loading="!!busy">{{
          drawer === "add" ? "测试并连接" : labels[drawer]
        }}</t-button>
      </form></t-drawer
    >
  </div>
</template>
