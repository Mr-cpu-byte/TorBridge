use std::io::{self, BufRead, Write};

use torbridge_arti::protocol::{PROTOCOL_VERSION, Request, Response, dispatch};
use torbridge_arti::runtime::RuntimeManager;

const MAX_FRAME_BYTES: usize = 64 * 1024;

enum FrameRead {
    Eof,
    Line,
    TooLong,
}

fn read_frame(reader: &mut impl BufRead, frame: &mut Vec<u8>) -> io::Result<FrameRead> {
    frame.clear();
    let mut too_long = false;

    loop {
        let (consumed, has_newline) = {
            let available = reader.fill_buf()?;
            if available.is_empty() {
                return Ok(if too_long {
                    FrameRead::TooLong
                } else if frame.is_empty() {
                    FrameRead::Eof
                } else {
                    FrameRead::Line
                });
            }

            let newline_position = available.iter().position(|byte| *byte == b'\n');
            let consumed = newline_position.map_or(available.len(), |position| position + 1);

            if !too_long {
                if frame.len() + consumed > MAX_FRAME_BYTES {
                    too_long = true;
                    frame.clear();
                } else {
                    frame.extend_from_slice(&available[..consumed]);
                }
            }

            (consumed, newline_position.is_some())
        };

        reader.consume(consumed);

        if has_newline {
            return Ok(if too_long {
                FrameRead::TooLong
            } else {
                FrameRead::Line
            });
        }
    }
}

fn write_response(writer: &mut impl Write, response: &Response) -> io::Result<()> {
    serde_json::to_writer(&mut *writer, response)?;
    writer.write_all(b"\n")?;
    writer.flush()
}

fn run() -> io::Result<()> {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut input = stdin.lock();
    let mut output = stdout.lock();
    let mut frame = Vec::new();
    let mut runtime = RuntimeManager::from_environment();

    loop {
        match read_frame(&mut input, &mut frame)? {
            FrameRead::Eof => break,
            FrameRead::TooLong => write_response(
                &mut output,
                &Response::failure(
                    "unknown".to_owned(),
                    "frame_too_large",
                    "The request exceeded the maximum frame size.",
                ),
            )?,
            FrameRead::Line => {
                if frame.iter().all(u8::is_ascii_whitespace) {
                    continue;
                }

                let response = match serde_json::from_slice::<Request>(&frame) {
                    Ok(request) => dispatch(request, &mut runtime),
                    Err(_) => Response::failure(
                        "unknown".to_owned(),
                        "invalid_json",
                        "The request must be a valid sidecar JSON object.",
                    ),
                };
                write_response(&mut output, &response)?;
            }
        }
    }

    let _ = PROTOCOL_VERSION;
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("torbridge-arti sidecar stopped: {error}");
        std::process::exit(1);
    }
}
