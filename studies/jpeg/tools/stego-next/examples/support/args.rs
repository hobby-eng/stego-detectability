//! The examples' command lines: arguments as the operating system passes them, so that a path
//! need not be UTF-8, parsed with the argument's name in every message, and one way to end.

use std::error::Error;
use std::ffi::{OsStr, OsString};
use std::fmt::Display;
use std::process::ExitCode;
use std::str::FromStr;

type Res<T> = Result<T, Box<dyn Error>>;

/// The arguments after the program's name.
pub fn arguments() -> Vec<OsString> {
    std::env::args_os().skip(1).collect()
}

/// Argument `value`, called `name` in messages, parsed as `T`: a number, or `String` for text.
pub fn parse<T>(name: &str, value: &OsStr) -> Res<T>
where
    T: FromStr,
    T::Err: Display,
{
    let text = value
        .to_str()
        .ok_or_else(|| format!("{name} is not UTF-8 text: {}", value.display()))?;
    text.parse()
        .map_err(|error| format!("{name} {text:?}: {error}").into())
}

/// Exit status 0 after success; after a refusal, the program's name and message on standard
/// error and the ordinary failure status 1.
pub fn exit(program: &str, result: Res<()>) -> ExitCode {
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{program}: {error}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::ffi::OsStrExt;

    /// A number is parsed with its argument's name in the message, and an argument that is not
    /// UTF-8 is an error, not a panic.
    #[test]
    fn arguments_are_parsed_with_their_names() {
        assert_eq!(parse::<usize>("ROWS", OsStr::new("12")).unwrap(), 12);
        assert_eq!(
            parse::<usize>("ROWS", OsStr::new("12x"))
                .unwrap_err()
                .to_string(),
            "ROWS \"12x\": invalid digit found in string"
        );
        assert_eq!(
            parse::<String>("PATH", OsStr::from_bytes(b"a\xffb"))
                .unwrap_err()
                .to_string(),
            "PATH is not UTF-8 text: a\u{fffd}b"
        );
        assert_eq!(parse::<String>("MODE", OsStr::new("all")).unwrap(), "all");
    }
}
