use std::io::Write;
use std::process::{Command, Stdio};

use serde_json::Value;

#[test]
fn emits_one_response_for_each_input_frame() {
    let mut child = Command::new(env!("CARGO_BIN_EXE_torbridge-arti"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("sidecar process starts");

    let mut stdin = child.stdin.take().expect("sidecar stdin");
    stdin
        .write_all(
            b"{\"protocol_version\":1,\"request_id\":\"one\",\"operation\":\"version\"}\n{bad json}\n",
        )
        .expect("write sidecar requests");
    drop(stdin);

    let output = child.wait_with_output().expect("sidecar exits");
    assert!(output.status.success());

    let responses: Vec<Value> = String::from_utf8(output.stdout)
        .expect("stdout is UTF-8")
        .lines()
        .map(|line| serde_json::from_str(line).expect("one JSON response per line"))
        .collect();

    assert_eq!(responses.len(), 2);
    assert_eq!(responses[0]["request_id"], "one");
    assert_eq!(responses[0]["ok"], true);
    assert_eq!(responses[1]["ok"], false);
    assert_eq!(responses[1]["error"]["code"], "invalid_json");
}
