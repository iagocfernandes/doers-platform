use std::{
    collections::HashSet,
    io::ErrorKind,
    path::{Path, PathBuf},
};
use tauri::Url;

pub const HOME: &str = "https://doers.srv1954243.hstgr.cloud/#office";
const APP_HOST: &str = "doers.srv1954243.hstgr.cloud";

fn safe_https(url: &Url) -> bool {
    url.scheme() == "https"
        && url.username().is_empty()
        && url.password().is_none()
        && url.port_or_known_default() == Some(443)
}

pub fn in_app(url: &Url) -> bool {
    safe_https(url) && url.host_str() == Some(APP_HOST)
}

pub fn external(url: &Url) -> bool {
    if url.host_str() == Some("connect.composio.dev") {
        let identifier = url.path().strip_prefix("/link/").unwrap_or("");
        return safe_https(url)
            && url.as_str().len() <= 2048
            && url.fragment().is_none()
            && !identifier.is_empty()
            && identifier
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'));
    }
    safe_https(url)
        && matches!(
            url.host_str(),
            Some(
                "auth.openai.com"
                    | "openai.com"
                    | "platform.openai.com"
                    | "help.openai.com"
                    | "openrouter.ai"
                    | "docs.google.com"
                    | "drive.google.com"
                    | "notion.so"
                    | "www.notion.so"
                    | "notion.site"
                    | "www.notion.site"
                    | "github.com"
            )
        )
}

pub fn download(url: &Url) -> bool {
    in_app(url)
        || (url.scheme() == "blob"
            && Url::parse(url.path())
                .map(|inner| in_app(&inner))
                .unwrap_or(false))
}

pub fn download_name(suggested: &std::path::Path) -> String {
    let value: String = suggested
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("download")
        .chars()
        .take(120)
        .map(|c| {
            if c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.' | ' ') {
                c
            } else {
                '_'
            }
        })
        .collect();
    let value = value.trim_matches([' ', '.']);
    if value.is_empty() {
        "download".into()
    } else {
        value.to_string()
    }
}

pub fn reserve_download(
    folder: &Path,
    suggested: &Path,
    reserved: &mut HashSet<PathBuf>,
) -> Option<PathBuf> {
    if !folder.is_dir() {
        return None;
    }
    let name = download_name(suggested);
    let path = Path::new(&name);
    let stem = path.file_stem()?.to_str()?;
    let extension = path
        .extension()
        .and_then(|s| s.to_str())
        .map(|s| format!(".{s}"))
        .unwrap_or_default();
    for counter in 0..10_000 {
        let candidate = folder.join(if counter == 0 {
            name.clone()
        } else {
            format!("{stem} ({counter}){extension}")
        });
        if reserved.contains(&candidate) {
            continue;
        }
        match candidate.symlink_metadata() {
            Ok(_) => continue,
            Err(error) if error.kind() == ErrorKind::NotFound => {
                reserved.insert(candidate.clone());
                return Some(candidate);
            }
            Err(_) => return None,
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    fn url(value: &str) -> Url {
        Url::parse(value).unwrap()
    }

    #[test]
    fn exact_https_origin_only() {
        assert!(in_app(&url(HOME)));
        assert!(in_app(&url(
            "https://doers.srv1954243.hstgr.cloud:443/api/platform"
        )));
        for value in [
            "http://doers.srv1954243.hstgr.cloud/",
            "https://doers.srv1954243.hstgr.cloud.evil.test/",
            "https://evil.test/doers.srv1954243.hstgr.cloud",
            "https://doers.srv1954243.hstgr.cloud:8443/",
            "https://user:pass@doers.srv1954243.hstgr.cloud/",
            "file:///tmp/x",
            "javascript:alert(1)",
        ] {
            assert!(!in_app(&url(value)), "{value}");
        }
    }

    #[test]
    fn external_links_do_not_launch_arbitrary_apps() {
        assert!(external(&url("https://auth.openai.com/codex/device")));
        assert!(external(&url("https://docs.google.com/document/d/example")));
        assert!(external(&url("https://drive.google.com/file/d/example")));
        for value in [
            "https://auth.openai.com.evil.test/",
            "https://auth.openai.com:444/",
            "http://auth.openai.com/",
            "https://user@auth.openai.com/",
            "file:///Applications/Terminal.app",
            "mailto:test@example.com",
            "doers://command",
            "https://evil.test/",
        ] {
            assert!(!external(&url(value)), "{value}");
        }
    }

    #[test]
    fn downloads_belong_to_app_origin() {
        assert!(download(&url(
            "blob:https://doers.srv1954243.hstgr.cloud/123"
        )));
        assert!(download(&url(
            "https://doers.srv1954243.hstgr.cloud/export"
        )));
        for value in [
            "blob:https://evil.test/123",
            "blob:null/123",
            "data:text/plain,hello",
            "file:///tmp/x",
            "https://auth.openai.com/export",
        ] {
            assert!(!download(&url(value)), "{value}");
        }
    }

    #[test]
    fn hosted_consent_opens_only_exact_composio_link_urls() {
        for value in [
            "https://connect.composio.dev/link/ln_example-123_abc",
            "https://connect.composio.dev:443/link/ln_example?source=doers",
        ] {
            let target = url(value);
            assert!(external(&target), "{value}");
            assert!(
                !in_app(&target),
                "authorization stays in the system browser"
            );
            assert!(!download(&target), "authorization is not a download");
        }
        for value in [
            "http://connect.composio.dev/link/ln_example",
            "https://connect.composio.dev:444/link/ln_example",
            "https://user:pass@connect.composio.dev/link/ln_example",
            "https://connect.composio.dev.evil.test/link/ln_example",
            "https://evil.test/link/ln_example?host=connect.composio.dev",
            "https://connect.composio.dev/",
            "https://connect.composio.dev/link/",
            "https://connect.composio.dev/link/ln_example/extra",
            "https://connect.composio.dev/link/ln%2Fexample",
            "https://connect.composio.dev/link/ln_example#fragment",
            "https://backend.composio.dev/link/ln_example",
        ] {
            assert!(!external(&url(value)), "{value}");
        }
        assert!(!external(&url(&format!(
            "https://connect.composio.dev/link/{}",
            "x".repeat(2048)
        ))));
    }

    #[test]
    fn filenames_cannot_escape_download_folder() {
        use std::path::Path;
        assert_eq!(download_name(Path::new("/tmp/report.pdf")), "report.pdf");
        assert_eq!(download_name(Path::new("../../secret.txt")), "secret.txt");
        assert_eq!(download_name(Path::new("..")), "download");
        assert_eq!(
            download_name(Path::new(".hidden\nreport?.pdf")),
            "hidden_report_.pdf"
        );
        assert!(download_name(Path::new(&"é".repeat(400))).len() <= 120);
        assert!(!download_name(Path::new("a\\b.txt")).contains('\\'));
    }

    #[test]
    fn simultaneous_downloads_never_choose_the_same_pending_path() {
        let folder = std::env::temp_dir().join(format!(
            "doers-download-test-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir(&folder).unwrap();
        let mut reserved = HashSet::new();
        let first = reserve_download(&folder, Path::new("report.pdf"), &mut reserved).unwrap();
        let second = reserve_download(&folder, Path::new("report.pdf"), &mut reserved).unwrap();
        assert_ne!(first, second);
        std::fs::write(&first, b"existing").unwrap();
        reserved.remove(&first);
        let third = reserve_download(&folder, Path::new("report.pdf"), &mut reserved).unwrap();
        assert_ne!(third, first);
        assert_ne!(third, second);
        std::fs::remove_dir_all(folder).unwrap();
    }
}
