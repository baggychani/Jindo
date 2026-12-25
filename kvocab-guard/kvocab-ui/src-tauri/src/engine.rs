use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{
    io::{self, BufRead, BufReader, BufWriter, Write},
    process::{Child, Command, Stdio},
    sync::mpsc::{self, Receiver, Sender},
    thread,
    time::Duration,
};

#[cfg(debug_assertions)]
fn command() -> io::Result<Command> {
    use std::path::{Path, PathBuf};

    // Cargo already supplies an absolute path. Keep the native drive spelling
    // for Python and SQLite instead of adding a Windows verbatim prefix.
    let root = Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(2)
        .expect("src-tauri is under kvocab-guard/kvocab-ui");
    let python = std::env::var_os("KVOCAB_PYTHON")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            root.join(if cfg!(windows) {
                ".venv/Scripts/python.exe"
            } else {
                ".venv/bin/python"
            })
        });
    let mut cmd = Command::new(python);
    cmd.current_dir(root)
        .env("PYTHONPATH", root.join("src"))
        .env("PYTHONUTF8", "1")
        .args(["-u", "-m", "kvocab_core.cli_server"]);
    Ok(cmd)
}

#[cfg(not(debug_assertions))]
fn command() -> io::Result<Command> {
    let mut dir = std::env::current_exe()?;
    dir.pop();
    dir.push("engine");
    let mut cmd = Command::new(dir.join("kvocab-sidecar.exe"));
    cmd.current_dir(dir);
    Ok(cmd)
}

fn validate(method: &str, params: &Value) -> Result<(), String> {
    // The desktop frontend can upload a selected file, never read arbitrary
    // paths, override the database location or erase the allowlist on reset.
    let keys: &[&str] = match method {
        "ping"
        | "init"
        | "list_levels_and_lessons"
        | "get_allowlist"
        | "get_db_counts"
        | "run_seed"
        | "ack_version"
        | "update_check"
        | "update_status" => &[],
        "update_download" | "update_install" | "update_on_exit" => {
            if cfg!(debug_assertions) {
                return Err("개발 환경에서는 업데이트 확인만 가능합니다.".into());
            }
            &[]
        }
        "save_target" => &["level", "lesson"],
        "save_draft" => &["text"],
        "add_to_allowlist" => &["text", "note", "allow_type"],
        "remove_from_allowlist" => &["item_id"],
        "search_dictionary" => &["query", "target_level", "target_lesson"],
        "analyze_text" => &["request_json"],
        "extract_document_upload" | "import_vocabulary_upload" => &["filename", "content_base64"],
        _ => return Err("지원하지 않는 분석기 명령입니다.".into()),
    };
    if !params
        .as_object()
        .is_some_and(|obj| obj.keys().all(|k| keys.contains(&k.as_str())))
    {
        return Err("잘못된 분석기 요청입니다.".into());
    }
    Ok(())
}

#[derive(Serialize)]
struct Request {
    id: u64,
    method: String,
    params: Value,
}

#[derive(Deserialize)]
struct Reply {
    id: u64,
    ok: bool,
    #[serde(default)]
    data: Value,
    error: Option<String>,
}

fn exchange(
    input: &mut impl Write,
    output: &mut impl BufRead,
    request: Request,
) -> io::Result<Reply> {
    serde_json::to_writer(&mut *input, &request)?;
    input.write_all(b"\n")?;
    input.flush()?;
    let mut line = String::new();
    if output.read_line(&mut line)? == 0 {
        return Err(io::Error::new(
            io::ErrorKind::UnexpectedEof,
            "분석기 연결이 끊겼습니다.",
        ));
    }
    let reply: Reply = serde_json::from_str(&line)?;
    if reply.id != request.id {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "분석기 응답 번호가 다릅니다.",
        ));
    }
    Ok(reply)
}

pub struct Sidecar {
    child: Child,
    requests: Sender<Request>,
    replies: Receiver<io::Result<Reply>>,
    id: u64,
}

impl Sidecar {
    fn start() -> io::Result<Self> {
        let mut cmd = command()?;
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
        }
        let mut child = cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
        let mut input = BufWriter::new(child.stdin.take().expect("piped stdin"));
        let mut output = BufReader::new(child.stdout.take().expect("piped stdout"));
        let (requests, rx) = mpsc::channel();
        let (tx, replies) = mpsc::channel();
        // Keep both pipe operations interruptible, including large uploads.
        thread::spawn(move || {
            for request in rx {
                let result = exchange(&mut input, &mut output, request);
                if tx.send(result).is_err() {
                    break;
                }
            }
        });
        Ok(Self {
            child,
            requests,
            replies,
            id: 0,
        })
    }

    fn request(&mut self, method: String, params: Value) -> Result<Reply, String> {
        self.id += 1;
        self.requests
            .send(Request {
                id: self.id,
                method,
                params,
            })
            .map_err(|_| "분석기 연결이 끊겼습니다.")?;
        self.replies
            .recv_timeout(Duration::from_secs(120))
            .map_err(|e| match e {
                mpsc::RecvTimeoutError::Timeout => "분석기 응답 시간이 초과되었습니다.",
                mpsc::RecvTimeoutError::Disconnected => "분석기 연결이 끊겼습니다.",
            })?
            .map_err(|e| e.to_string())
    }
}

impl Drop for Sidecar {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

pub fn call(slot: &mut Option<Sidecar>, method: String, params: Value) -> Result<Value, String> {
    #[cfg(debug_assertions)]
    if method == "reload_engine" {
        slot.take();
        return call(slot, "init".into(), serde_json::json!({}));
    }
    validate(&method, &params)?;
    if !matches!(slot.as_mut().map(|s| s.child.try_wait()), Some(Ok(None))) {
        *slot = Some(Sidecar::start().map_err(|e| format!("분석기를 시작할 수 없습니다. {e}"))?);
    }
    match slot.as_mut().unwrap().request(method, params) {
        Ok(reply) if reply.ok => Ok(reply.data),
        Ok(reply) => Err(reply
            .error
            .unwrap_or_else(|| "분석기 요청에 실패했습니다.".into())),
        Err(err) => {
            // Restart for the *next* call. Never replay a possible write.
            slot.take();
            Err(err)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn restricts_methods_and_parameters_before_starting_the_engine() {
        let mut slot = None;
        for (method, params) in [
            ("extract_text_from_file", json!({"file_path":"secret.txt"})),
            ("get_cover_base64", json!({"level":"1A"})),
            ("init", json!({"db_path":"other.db"})),
            ("run_seed", json!({"preserve_allowlist":false})),
            ("ping", Value::Null),
        ] {
            assert!(call(&mut slot, method.into(), params).is_err());
            assert!(slot.is_none());
        }
    }

    #[test]
    fn updates_accept_no_arguments_and_only_check_in_debug() {
        for method in ["update_check", "update_status"] {
            assert!(validate(method, &json!({})).is_ok());
            assert!(validate(method, &json!({"url": "custom"})).is_err());
        }
        for method in ["update_download", "update_install", "update_on_exit"] {
            assert_eq!(
                validate(method, &json!({})).is_ok(),
                !cfg!(debug_assertions)
            );
            assert!(validate(method, &json!({"path": "custom"})).is_err());
        }
    }

    #[test]
    fn json_lines_keep_korean_text_and_embedded_line_breaks() {
        let mut input = Vec::new();
        let mut output = "{\"id\":2,\"ok\":true,\"data\":\"감기\"}\r\nnext\n".as_bytes();
        let req = Request {
            id: 2,
            method: "search_dictionary".into(),
            params: json!({"query":"감기\n학교"}),
        };
        let reply = exchange(&mut input, &mut output, req).unwrap();
        let line = String::from_utf8(input).unwrap();
        assert_eq!(line.lines().count(), 1);
        assert_eq!(
            serde_json::from_str::<Value>(&line).unwrap()["params"]["query"],
            "감기\n학교"
        );
        assert_eq!(output, b"next\n");
        assert_eq!(reply.data, "감기");
    }

    #[test]
    fn broken_replies_are_not_passed_to_the_page() {
        for mut output in [
            "".as_bytes(),
            b"invalid\n",
            br#"{"id":2,"ok":true,"data":"wrong"}"#,
        ] {
            let req = Request {
                id: 1,
                method: "ping".into(),
                params: json!({}),
            };
            assert!(exchange(&mut Vec::new(), &mut output, req).is_err());
        }
    }

    #[cfg(debug_assertions)]
    #[test]
    #[ignore = "requires the Python environment in .venv or KVOCAB_PYTHON"]
    fn live_sidecar_handles_uploads_and_restarts_after_exit() {
        let mut slot = None;
        assert_eq!(call(&mut slot, "ping".into(), json!({})).unwrap(), "pong");
        let args =
            json!({"filename":"예문.txt","content_base64":"7Jik64qY7J2AIOuIiOydtCDsmYDsmpQu"});
        let doc = call(&mut slot, "extract_document_upload".into(), args).unwrap();
        assert_eq!(doc["text"], "오늘은 눈이 와요.");
        assert!(call(&mut slot, "extract_document_upload".into(), json!({})).is_err());
        let process = slot.as_mut().unwrap();
        assert_eq!(process.id, 3);
        process.child.kill().unwrap();
        process.child.wait().unwrap();
        assert_eq!(call(&mut slot, "ping".into(), json!({})).unwrap(), "pong");
        assert_eq!(slot.unwrap().id, 1);
    }
}
