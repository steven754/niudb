mod import;
use axum::{
    extract::{DefaultBodyLimit, State},
    http::{header, HeaderMap, StatusCode},
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use rand::Rng;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    process::Stdio,
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};
use subtle::ConstantTimeEq;
use tokio::{
    io::AsyncWriteExt,
    process::Command,
    sync::Semaphore,
    time::{sleep, timeout},
};

type Sessions = HashMap<String, (Instant, String)>;
struct App {
    sessions: Mutex<Sessions>,
    attempts: Mutex<Vec<Instant>>,
    slots: Semaphore,
    hash: Vec<u8>,
}
fn fail(status: StatusCode, msg: &str) -> Response {
    (status, Json(json!({"error":msg}))).into_response()
}
async fn driver(data: Value) -> Result<Value, ()> {
    let mut child = Command::new("python3")
        .arg("driver.py")
        .env_remove("ADMIN_PASSWORD")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .kill_on_drop(true)
        .spawn()
        .map_err(|_| ())?;
    child
        .stdin
        .take()
        .unwrap()
        .write_all(data.to_string().as_bytes())
        .await
        .map_err(|_| ())?;
    let out = child.wait_with_output().await.map_err(|_| ())?;
    serde_json::from_slice(&out.stdout).map_err(|_| ())
}
async fn call(data: Value) -> Value {
    match timeout(Duration::from_secs(900), driver(data)).await {
        Ok(Ok(v)) => v,
        _ => json!({"error":"执行失败或超时，请检查任务及数据库状态"}),
    }
}
async fn api(State(app): State<Arc<App>>, h: HeaderMap, Json(mut body): Json<Value>) -> Response {
    if h.get("x-niudb").is_none() || !body.is_object() {
        return fail(StatusCode::BAD_REQUEST, "请求格式错误");
    }
    let Ok(_permit) = app.slots.try_acquire() else {
        return fail(StatusCode::TOO_MANY_REQUESTS, "服务繁忙");
    };
    let action = body["action"].as_str().unwrap_or("").to_owned();
    if action == "login" {
        {
            let mut attempts = app.attempts.lock().unwrap();
            attempts.retain(|t| t.elapsed().as_secs() < 60);
            if attempts.len() >= 12 {
                return fail(StatusCode::TOO_MANY_REQUESTS, "请一分钟后重试");
            }
            attempts.push(Instant::now());
        }
        let user = body["user"].as_str().unwrap_or("").to_owned();
        let pass = body["password"].as_str().unwrap_or("");
        let valid = if user == "admin" {
            bool::from(app.hash.ct_eq(&Sha256::digest(pass.as_bytes())[..]))
        } else {
            call(json!({"action":"authenticate","user":user,"password":pass})).await["valid"]
                == true
        };
        if !valid {
            return fail(StatusCode::UNAUTHORIZED, "用户名或密码不正确");
        }
        let token = format!(
            "{:032x}{:032x}",
            rand::thread_rng().gen::<u128>(),
            rand::thread_rng().gen::<u128>()
        );
        let mut s = app.sessions.lock().unwrap();
        s.retain(|_, (t, _)| t.elapsed().as_secs() < 28800);
        s.insert(token.clone(), (Instant::now(), user.clone()));
        return Json(json!({"token":token,"user":user})).into_response();
    }
    let token = h
        .get("authorization")
        .and_then(|x| x.to_str().ok())
        .unwrap_or("");
    let user = {
        let mut s = app.sessions.lock().unwrap();
        if action == "logout" {
            s.remove(token);
            return Json(json!({})).into_response();
        }
        match s.get(token) {
            Some((t, u)) if t.elapsed().as_secs() < 28800 => u.clone(),
            _ => return fail(StatusCode::UNAUTHORIZED, "请重新登录"),
        }
    };
    if !matches!(
        action.as_str(),
        "list"
            | "add"
            | "edit"
            | "remove"
            | "overview"
            | "users"
            | "createUser"
            | "changePassword"
            | "dropUser"
            | "grant"
            | "revoke"
            | "privileges"
            | "createDb"
            | "dropDb"
            | "query"
            | "backup"
            | "restore"
            | "backups"
            | "schedule"
            | "members"
            | "member"
            | "removeMember"
            | "audit"
            | "host"
            | "start"
            | "stop"
            | "restart"
            | "logs"
            | "sessions"
            | "kill"
            | "tables"
            | "settings"
            | "slow"
            | "preview"
            | "importCsv"
            | "ping"
            | "features"
    ) {
        return fail(StatusCode::BAD_REQUEST, "未知操作");
    }
    if user != "admin" && !matches!(action.as_str(), "list" | "overview" | "tables") {
        return fail(StatusCode::FORBIDDEN, "只读成员无此权限");
    }
    if matches!(
        action.as_str(),
        "dropUser" | "dropDb" | "restore" | "remove" | "stop" | "restart" | "kill" | "removeMember"
    ) && (body["confirm"] != body["id"] || !body["id"].is_string())
    {
        return fail(StatusCode::BAD_REQUEST, "请确认目标名称");
    }
    if action == "features" {
        return Json(json!({"hosting":std::env::var("ENABLE_DOCKER").is_ok_and(|v| v=="1")}))
            .into_response();
    }
    if action == "importCsv" {
        match import::parse(body["csv"].as_str().unwrap_or("")) {
            Ok(v) => {
                body["batch"] = v;
                body["csv"] = Value::Null
            }
            Err(msg) => return fail(StatusCode::BAD_REQUEST, msg),
        }
    }
    body["actor"] = json!(user);
    let subject = body["id"].as_str().unwrap_or("").to_owned();
    let data = call(body).await;
    if matches!(action.as_str(), "member" | "removeMember") && data.get("error").is_none() {
        app.sessions
            .lock()
            .unwrap()
            .retain(|_, (_, u)| u != &subject);
    }
    Json(data).into_response()
}
#[tokio::main]
async fn main() {
    let password = std::env::var("ADMIN_PASSWORD").expect("ADMIN_PASSWORD");
    assert!(
        password.len() >= 16,
        "use a random administrator password of at least 16 bytes"
    );
    let app = Arc::new(App {
        sessions: Mutex::new(HashMap::new()),
        attempts: Mutex::new(Vec::new()),
        slots: Semaphore::new(8),
        hash: Sha256::digest(password.as_bytes()).to_vec(),
    });
    tokio::spawn(async {
        loop {
            sleep(Duration::from_secs(60)).await;
            call(json!({"action":"tick","actor":"scheduler"})).await;
        }
    });
    let security_headers = axum::middleware::map_response(|mut res: Response| async move {
        let h = res.headers_mut();
        h.insert(header::X_FRAME_OPTIONS, "DENY".parse().unwrap());
        h.insert(header::CACHE_CONTROL, "no-store".parse().unwrap());
        h.insert(header::X_CONTENT_TYPE_OPTIONS, "nosniff".parse().unwrap());
        h.insert(header::CONTENT_SECURITY_POLICY,"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'".parse().unwrap());
        res
    });
    let router = Router::new()
        .route("/health", get(|| async { "ok" }))
        .route("/api", post(api))
        .fallback_service(tower_http::services::ServeDir::new("ui/dist"))
        .layer(DefaultBodyLimit::max(8 * 1024 * 1024))
        .layer(security_headers)
        .with_state(app);
    let addr = std::env::var("LISTEN").unwrap_or("127.0.0.1:8099".into());
    axum::serve(tokio::net::TcpListener::bind(addr).await.unwrap(), router)
        .await
        .unwrap()
}
