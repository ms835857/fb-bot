use serde_json::Value;
use std::io::Read;
use std::path::Path;
use std::path::PathBuf;
use std::time::Duration;

pub type Result<T> = std::result::Result<T, String>;

#[derive(Clone)]
pub enum Body {
    Json(Value),
    Video(PathBuf),
    Download(PathBuf),
}

pub struct Client {
    origin: String,
    agent: ureq::Agent,
}

impl Client {
    pub fn new(origin: String) -> Self {
        let config = ureq::Agent::config_builder()
            .http_status_as_error(false)
            .max_redirects(0)
            .timeout_global(Some(Duration::from_secs(310)))
            .proxy(None)
            .build();
        Self {
            origin,
            agent: config.into(),
        }
    }

    pub fn request(&self, path: &str, body: Option<Body>) -> Result<Value> {
        let url = format!("{}{path}", self.origin);
        let response = match body {
            None => self.agent.get(&url).call(),
            Some(Body::Json(value)) => self.agent.post(&url).send_json(value),
            Some(Body::Video(path)) => {
                let file =
                    std::fs::File::open(path).map_err(|_| "Could not open the selected MP4.")?;
                let size = file
                    .metadata()
                    .map_err(|_| "Could not read the selected MP4.")?
                    .len();
                if !(12..=64 * 1024 * 1024).contains(&size) {
                    return Err("Choose an MP4 file up to 64 MB.".into());
                }
                self.agent
                    .post(&url)
                    .header("Content-Type", "video/mp4")
                    .header("Content-Length", size.to_string())
                    .send(file)
            }
            Some(Body::Download(path)) => return self.save_video(&url, &path),
        }
        .map_err(|_| "Dispatch Desktop could not reach the local backend.")?;
        let status = response.status();
        let data: Value = response
            .into_body()
            .read_json()
            .map_err(|_| "The backend returned an unreadable response.")?;
        if !status.is_success() {
            return Err(data["error"]
                .as_str()
                .unwrap_or("The dashboard action failed.")
                .into());
        }
        Ok(data)
    }

    fn save_video(&self, url: &str, path: &Path) -> Result<Value> {
        let response = self
            .agent
            .get(url)
            .call()
            .map_err(|_| "Could not download the Reel.")?;
        if !response.status().is_success()
            || response
                .headers()
                .get("Content-Type")
                .and_then(|header| header.to_str().ok())
                != Some("video/mp4")
        {
            return Err("The Reel video is unavailable.".into());
        }
        let destination = path
            .parent()
            .filter(|parent| !parent.as_os_str().is_empty())
            .ok_or("Choose a local save location.")?;
        let mut staged = tempfile::NamedTempFile::new_in(destination)
            .map_err(|_| "Could not create a local MP4.")?;
        let mut source = response
            .into_body()
            .into_reader()
            .take(64 * 1024 * 1024 + 1);
        let length =
            std::io::copy(&mut source, &mut staged).map_err(|_| "Could not save the Reel MP4.")?;
        if !(12..=64 * 1024 * 1024).contains(&length) {
            return Err("The Reel download was incomplete or exceeded 64 MB.".into());
        }
        staged
            .persist(path)
            .map_err(|_| "Could not write to the selected location.")?;
        Ok(Value::Null)
    }

    pub fn snapshot(&self, kind: &str) -> Result<Snapshot> {
        Ok(Snapshot {
            facebook: self.request("/api/state", None)?,
            instagram: self.request("/api/instagram", None)?,
            cleanup: self.request(&format!("/api/cleanup/{kind}"), None)?,
            timer: self.request(
                if kind == "groups" {
                    "/api/cleanup/timer/groups"
                } else {
                    "/api/cleanup/timer"
                },
                None,
            )?,
            desktop: self.request("/api/desktop", None)?,
        })
    }
}

#[derive(Default)]
pub struct Snapshot {
    pub facebook: Value,
    pub instagram: Value,
    pub cleanup: Value,
    pub timer: Value,
    pub desktop: Value,
}
