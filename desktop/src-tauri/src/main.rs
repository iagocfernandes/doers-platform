#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod policy;

use std::{collections::HashSet, path::PathBuf, sync::Mutex};

use tauri::{
    menu::{MenuBuilder, MenuItem, SubmenuBuilder},
    webview::{DownloadEvent, NewWindowResponse, PermissionKind, PermissionResponse},
    Manager, WebviewUrl, WebviewWindowBuilder, WindowEvent,
};

fn open_browser(url: &tauri::Url) {
    if policy::external(url) || policy::in_app(url) {
        // This is a native-only helper; no opener plugin or command is exposed to web content.
        if tauri_plugin_opener::open_url(url.as_str(), None::<&str>).is_err() {
            eprintln!("Could not open the system browser");
        }
    }
}

fn blocked_link(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.set_title("Doers · Link externo não permitido");
    }
}

fn show_main(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn show_connection_help(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("connection") {
        let _ = window.show();
        let _ = window.set_focus();
        return;
    }
    let handle = app.clone();
    let _ = WebviewWindowBuilder::new(app, "connection", WebviewUrl::App("index.html".into()))
        .title("Doers · Conexão")
        .inner_size(560.0, 390.0)
        .resizable(false)
        .center()
        .on_navigation(move |url| {
            if policy::in_app(url) {
                if let Some(window) = handle.get_webview_window("main") {
                    let _ = window.navigate(policy::HOME.parse().expect("fixed HTTPS URL"));
                    show_main(&handle);
                }
                if let Some(window) = handle.get_webview_window("connection") {
                    let _ = window.close();
                }
                false
            } else {
                // Only bundled assets can navigate in the connection help window.
                url.scheme() == "tauri"
                    || (url.scheme() == "http" && url.host_str() == Some("tauri.localhost"))
            }
        })
        .on_new_window(|_, _| NewWindowResponse::Deny)
        .on_permission_request(|_, _| PermissionResponse::Deny)
        .build();
}

fn main() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let handle = app.handle().clone();
            let navigation_handle = handle.clone();
            let downloads = Mutex::new(HashSet::<PathBuf>::new());
            let home_url = tauri::Url::parse(policy::HOME)?;
            let desktop_marker = format!(
                r#"if (window === window.top && location.origin === "{}") {{
                    Object.defineProperty(window, "__DOERS_DESKTOP__", {{ value: true }});
                }}"#,
                home_url.origin().ascii_serialization()
            );
            WebviewWindowBuilder::new(app, "main", WebviewUrl::External(home_url))
                .title("Doers")
                .inner_size(1440.0, 940.0)
                .min_inner_size(960.0, 640.0)
                .center()
                .devtools(cfg!(debug_assertions))
                .initialization_script(desktop_marker)
                .on_navigation(move |url| {
                    if policy::in_app(url) {
                        if let Some(window) = navigation_handle.get_webview_window("main") {
                            let _ = window.set_title("Doers");
                        }
                        return true;
                    }
                    if policy::external(url) {
                        open_browser(url);
                    } else {
                        blocked_link(&navigation_handle);
                    }
                    false
                })
                .on_new_window(move |url, _| {
                    if policy::in_app(&url) {
                        if let Some(window) = handle.get_webview_window("main") {
                            let _ = window.navigate(url);
                        }
                    } else if policy::external(&url) {
                        open_browser(&url);
                    } else {
                        blocked_link(&handle);
                    }
                    NewWindowResponse::Deny
                })
                .on_permission_request(|webview, kind| {
                    let trusted = webview
                        .url()
                        .map(|url| policy::in_app(&url))
                        .unwrap_or(false);
                    if trusted && kind == PermissionKind::Microphone {
                        PermissionResponse::Default
                    } else {
                        PermissionResponse::Deny
                    }
                })
                .on_download(move |webview, event| match event {
                    DownloadEvent::Requested { url, destination } => {
                        if !policy::download(&url) {
                            return false;
                        }
                        let Ok(folder) = webview.app_handle().path().download_dir() else {
                            return false;
                        };
                        let Ok(mut reserved) = downloads.lock() else {
                            return false;
                        };
                        let Some(candidate) =
                            policy::reserve_download(&folder, destination, &mut reserved)
                        else {
                            return false;
                        };
                        *destination = candidate;
                        true
                    }
                    DownloadEvent::Finished { path, success, .. } => {
                        if let Some(path) = path {
                            if let Ok(mut reserved) = downloads.lock() {
                                reserved.remove(&path);
                            }
                        }
                        if !success {
                            eprintln!("Download did not complete");
                        }
                        true
                    }
                    _ => false,
                })
                .build()?;

            let home =
                MenuItem::with_id(app, "home", "Abrir escritório", true, Some("CmdOrCtrl+1"))?;
            let reload = MenuItem::with_id(app, "reload", "Recarregar", true, Some("CmdOrCtrl+R"))?;
            // These shortcuts are handled in the WebView so editors and IME receive the real keys.
            let back = MenuItem::with_id(app, "back", "Voltar", true, None::<&str>)?;
            let forward = MenuItem::with_id(app, "forward", "Avançar", true, None::<&str>)?;
            let new_page = MenuItem::with_id(app, "new-page", "Nova página", true, None::<&str>)?;
            let copy_page_link =
                MenuItem::with_id(app, "copy-page-link", "Copiar link da página", true, None::<&str>)?;
            let browser = MenuItem::with_id(
                app,
                "browser",
                "Abrir no navegador",
                true,
                Some("CmdOrCtrl+Shift+B"),
            )?;
            let connection =
                MenuItem::with_id(app, "connection", "Ajuda de conexão", true, None::<&str>)?;
            let application = SubmenuBuilder::new(app, "Doers")
                .about(None)
                .separator()
                .services()
                .separator()
                .hide()
                .hide_others()
                .show_all()
                .separator()
                .quit()
                .build()?;
            let edit = SubmenuBuilder::new(app, "Editar")
                .undo()
                .redo()
                .separator()
                .cut()
                .copy()
                .paste()
                .select_all()
                .build()?;
            let office = SubmenuBuilder::new(app, "Escritório")
                .items(&[&home, &reload, &back, &forward])
                .separator()
                .items(&[&new_page, &copy_page_link])
                .separator()
                .items(&[&browser, &connection])
                .build()?;
            let window = SubmenuBuilder::new(app, "Janela")
                .minimize()
                .maximize()
                .fullscreen()
                .separator()
                .close_window()
                .build()?;
            app.set_menu(
                MenuBuilder::new(app)
                    .items(&[&application, &edit, &office, &window])
                    .build()?,
            )?;
            Ok(())
        })
        .on_menu_event(|app, event| {
            if event.id().as_ref() == "connection" {
                show_connection_help(app);
                return;
            }
            if let Some(window) = app.get_webview_window("main") {
                match event.id().as_ref() {
                    "home" => {
                        let _ = window.navigate(policy::HOME.parse().expect("fixed HTTPS URL"));
                        show_main(app);
                    }
                    "reload" => {
                        let _ = window.reload();
                        show_main(app);
                    }
                    command @ ("back" | "forward" | "new-page" | "copy-page-link") => {
                        if window.url().is_ok_and(|url| policy::in_app(&url)) {
                            let _ = window.eval(format!(
                                "document.dispatchEvent(new CustomEvent('doers:desktop-menu-command', {{ detail: '{command}' }}))"
                            ));
                        }
                    }
                    "browser" => open_browser(
                        &window
                            .url()
                            .unwrap_or_else(|_| policy::HOME.parse().expect("fixed HTTPS URL")),
                    ),
                    _ => (),
                }
            }
        })
        .on_window_event(|window, event| {
            if window.label() == "main" {
                if let WindowEvent::CloseRequested { api, .. } = event {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("Doers could not start");

    app.run(|app, event| {
        #[cfg(target_os = "macos")]
        if let tauri::RunEvent::Reopen { .. } = event {
            show_main(app);
        }
    });
}
