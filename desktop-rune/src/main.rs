#![forbid(unsafe_code)]

mod api;
mod facebook;
mod instagram;
mod ui;

use std::collections::HashMap;
use std::path::PathBuf;
use std::time::{Duration, Instant};

use api::{Body, Client, Snapshot};
use rune::{
    App, AppSpec, Color, Curve, Cx, Easing, El, Latest, ScrollSpec, TextEdit, Transition, Tx, col,
    el, row,
};
use serde_json::{Value, json};
use ui::*;

#[derive(Clone, Copy, Debug, Default, PartialEq)]
enum View {
    #[default]
    Drafts,
    FacebookSchedule,
    Groups,
    Cleanup,
    GroupCleanup,
    Settings,
    AutomationSettings,
    Instagram,
    InstagramSchedule,
    InstagramIdeas,
    InstagramPublishing,
    InstagramLeads,
}

impl View {
    fn instagram(self) -> bool {
        matches!(
            self,
            Self::Instagram
                | Self::InstagramSchedule
                | Self::InstagramIdeas
                | Self::InstagramPublishing
                | Self::InstagramLeads
        )
    }
}

enum Effect {
    None,
    Ideas(bool),
    Clear(Vec<String>),
    UseIdea(bool, usize),
    Connected(bool),
    ManualReel,
    Audio(u64),
}

struct Response {
    outcome: api::Result<Value>,
    snapshot: api::Result<Snapshot>,
    kind: &'static str,
    message: &'static str,
    effect: Effect,
}

struct State {
    origin: String,
    view: View,
    values: HashMap<String, TextEdit>,
    data: Snapshot,
    request: Latest<Response>,
    busy: bool,
    task: &'static str,
    notice: String,
    error: bool,
    cleanup_kind: &'static str,
    cleanup_confirm: Option<&'static str>,
    refresh_at: Instant,
    facebook_ideas: Vec<Value>,
    instagram_ideas: Vec<Value>,
    instagram_tracks: Vec<Value>,
    instagram_audio_status: String,
    instagram_context: (String, String),
    expanded_ig: Option<u64>,
    form_menu: Option<String>,
    edit_ai_key: bool,
    edit_ig_token: bool,
    compose_ig: bool,
    audio_picker: Option<u64>,
}

impl Default for State {
    fn default() -> Self {
        Self {
            origin: std::env::var("DISPATCH_DESKTOP_ORIGIN")
                .unwrap_or_else(|_| "http://127.0.0.1:8765".into()),
            view: View::Drafts,
            values: HashMap::new(),
            data: Snapshot::default(),
            request: Latest::default(),
            busy: false,
            task: "",
            notice: String::new(),
            error: false,
            cleanup_kind: "friends",
            cleanup_confirm: None,
            refresh_at: Instant::now() + Duration::from_secs(15),
            facebook_ideas: Vec::new(),
            instagram_ideas: Vec::new(),
            instagram_tracks: Vec::new(),
            instagram_audio_status: String::new(),
            instagram_context: Default::default(),
            expanded_ig: None,
            form_menu: None,
            edit_ai_key: false,
            edit_ig_token: false,
            compose_ig: false,
            audio_picker: None,
        }
    }
}

impl State {
    fn value<'a>(&'a self, key: &str, fallback: &'a str) -> &'a str {
        self.values
            .get(key)
            .map_or(fallback, |field| field.text.as_str())
    }

    fn set(&mut self, key: &str, value: impl Into<String>) {
        self.values.insert(key.into(), TextEdit::new(value));
    }

    fn switch(&mut self, view: View, tx: &mut Tx) {
        if self.view != view {
            self.view = view;
            self.form_menu = None;
            self.cleanup_confirm = None;
            let kind = match view {
                View::Cleanup => "friends",
                View::GroupCleanup => "groups",
                _ => self.cleanup_kind,
            };
            if kind != self.cleanup_kind {
                self.cleanup_kind = kind;
                self.values.remove("cleanup-filter");
                self.data.cleanup = Value::Null;
                self.data.timer = Value::Null;
                self.refresh();
            }
            tx.animated();
            tx.scroll_to_instant("workspace-scroll", 0.0, 0.0);
        }
    }

    fn post(
        &mut self,
        path: impl Into<String>,
        data: Value,
        message: &'static str,
        effect: Effect,
    ) {
        self.start(vec![(path.into(), Body::Json(data))], message, effect);
    }

    fn upload(&mut self, id: u64, path: PathBuf, caption: Option<String>) {
        let mut actions = Vec::new();
        if let Some(caption) = caption {
            actions.push((
                format!("/api/instagram/post/{id}"),
                Body::Json(json!({"action":"save","caption":caption})),
            ));
        }
        actions.push((format!("/api/instagram/upload/{id}"), Body::Video(path)));
        self.start(
            actions,
            "Video attached. Review it before approving.",
            Effect::Clear(vec![format!("ig-caption-{id}")]),
        );
    }

    fn refresh(&mut self) {
        self.start(Vec::new(), "", Effect::None);
    }

    fn download_reel(&mut self, id: u64, path: PathBuf) {
        self.start(
            vec![(format!("/api/instagram/video/{id}"), Body::Download(path))],
            "Reel MP4 saved.",
            Effect::None,
        );
    }

    fn start(&mut self, actions: Vec<(String, Body)>, message: &'static str, effect: Effect) {
        if self.busy {
            return;
        }
        self.busy = true;
        self.task = if actions.is_empty() { "" } else { "Working…" };
        let origin = self.origin.clone();
        let kind = self.cleanup_kind;
        self.request.request((), move |_| {
            let api = Client::new(origin);
            let outcome = actions
                .into_iter()
                .try_fold(Value::Null, |_, (path, body)| {
                    api.request(&path, Some(body))
                });
            Response {
                outcome,
                snapshot: api.snapshot(kind),
                message,
                effect,
                kind,
            }
        });
    }

    fn poll(&mut self, tx: &mut Tx) -> bool {
        tx.wake_after(Duration::from_secs(15));
        if let Some(answer) = self.request.take() {
            self.busy = false;
            self.task = "";
            self.refresh_at = Instant::now() + Duration::from_secs(15);
            let loading_only = answer.message.is_empty();
            let loading_audio = matches!(&answer.effect, Effect::Audio(_));
            match answer.outcome {
                Ok(data) => {
                    match answer.effect {
                        Effect::None => {}
                        Effect::Ideas(instagram) => {
                            if instagram {
                                self.instagram_ideas = items(&data["ideas"]).to_vec();
                                self.instagram_tracks = items(&data["tracks"]).to_vec();
                                self.instagram_audio_status =
                                    str_value(&data["audio_status"]).into();
                            } else {
                                self.facebook_ideas = items(&data["ideas"]).to_vec();
                            }
                        }
                        Effect::Clear(fields) => {
                            for name in fields {
                                self.values.remove(&name);
                            }
                        }
                        Effect::Connected(instagram) => {
                            if instagram {
                                self.edit_ig_token = false;
                            } else {
                                self.edit_ai_key = false;
                            }
                            tx.animated();
                        }
                        Effect::ManualReel => {
                            self.compose_ig = false;
                            for field in
                                ["ig-manual-topic", "ig-manual-caption", "ig-manual-audience", "ig-template-topic"]
                            {
                                self.values.remove(field);
                            }
                            if self.view == View::Instagram {
                                tx.scroll_into_view(format!("ig-post-{}", number(&data["id"])));
                            }
                        }
                        Effect::Audio(id) => {
                            self.instagram_tracks = items(&data["tracks"]).to_vec();
                            self.instagram_audio_status =
                                if let Some(status) = data["audio_status"].as_str() {
                                    status.into()
                                } else if self.instagram_tracks.is_empty() {
                                    "Meta returned no tracks for this search.".into()
                                } else {
                                    String::new()
                                };
                            if self.view == View::Instagram && self.audio_picker == Some(id) {
                                tx.scroll_into_view(format!("ig-audio-results-{id}"));
                            }
                        }
                        Effect::UseIdea(instagram, index) => {
                            let ideas = if instagram {
                                &mut self.instagram_ideas
                            } else {
                                &mut self.facebook_ideas
                            };
                            if index < ideas.len() {
                                ideas.remove(index);
                            }
                            let id = number(if instagram {
                                &data["id"]
                            } else {
                                &data["draft_id"]
                            });
                            if id != 0 && self.view.instagram() == instagram {
                                if instagram {
                                    self.switch(View::Instagram, tx);
                                }
                                tx.scroll_into_view(format!(
                                    "{}-{id}",
                                    if instagram { "ig-post" } else { "fb-post" }
                                ));
                            }
                        }
                    }
                    if !loading_only {
                        self.notice = answer.message.into();
                        self.error = false;
                    }
                }
                Err(error) => {
                    if loading_audio {
                        self.instagram_tracks.clear();
                        self.instagram_audio_status = error.clone();
                    }
                    self.notice = error;
                    self.error = true;
                }
            }
            match answer.snapshot {
                Ok(mut data) => {
                    if answer.kind != self.cleanup_kind {
                        data.cleanup = std::mem::take(&mut self.data.cleanup);
                        data.timer = std::mem::take(&mut self.data.timer);
                        self.refresh_at = Instant::now();
                    }
                    self.data = data;
                    if loading_only && self.notice == "Could not refresh the workspace." {
                        self.notice.clear();
                        self.error = false;
                    }
                }
                Err(_) if !self.error => {
                    self.notice = "Could not refresh the workspace.".into();
                    self.error = true;
                }
                Err(_) => {}
            }
            return true;
        }
        if !self.busy && Instant::now() >= self.refresh_at {
            self.refresh();
        }
        false
    }

    fn confirm(&mut self, message: &str) {
        self.notice = message.into();
        self.error = false;
    }
}

fn subnav(state: &State, accent: u32, sections: &[(&str, &str, View)]) -> El {
    row().w_full().gap(4.0).flex_wrap().children(
        sections
            .iter()
            .map(|&(label, key, view)| nav(label, key, state.view == view, accent, view)),
    )
}

fn view(state: &State, _: &mut Cx<State>) -> El {
    let on_instagram = state.view.instagram();
    let accent = if on_instagram { PINK } else { BLUE };
    let sidebar = glass(col().w(180.0).h_full().gap(7.0).padding(12.0), 20.0)
        .child(
            row()
                .items_center()
                .gap(10.0)
                .px(5.0)
                .pt(7.0)
                .pb(14.0)
                .child(
                    el().size(34.0, 34.0)
                        .radius(11.0)
                        .center()
                        .gradient(color(0xc9c7ff), color(0x8fa7ef))
                        .child(line("D", 18.0, 0x181a31)),
                )
                .child(
                    col()
                        .gap(1.0)
                        .child(line("Dispatch", 17.0, INK))
                        .child(line("Desktop", 11.0, MUTED)),
                ),
        )
        .child(nav(
            "Facebook",
            "platform-facebook",
            !on_instagram,
            BLUE,
            View::Drafts,
        ))
        .child(nav(
            "Instagram",
            "platform-instagram",
            on_instagram,
            PINK,
            View::Instagram,
        ));
    let (tabs, sub_tabs) = if on_instagram {
        let posts = matches!(state.view, View::Instagram | View::InstagramSchedule);
        let top = row().gap(3.0).flex_wrap().children(
            [
                ("Posts", "ig-tab-posts", View::Instagram, posts),
                (
                    "Ideas",
                    "ig-tab-ideas",
                    View::InstagramIdeas,
                    state.view == View::InstagramIdeas,
                ),
                (
                    "Publishing",
                    "ig-tab-publishing",
                    View::InstagramPublishing,
                    state.view == View::InstagramPublishing,
                ),
                (
                    "Leads",
                    "ig-tab-leads",
                    View::InstagramLeads,
                    state.view == View::InstagramLeads,
                ),
            ]
            .into_iter()
            .map(|(label, key, view, active)| nav(label, key, active, PINK, view)),
        );
        let nested = posts.then(|| {
            subnav(
                state,
                PINK,
                &[
                    ("Drafts & history", "ig-posts-drafts", View::Instagram),
                    (
                        "Scheduled Reels",
                        "ig-posts-schedule",
                        View::InstagramSchedule,
                    ),
                ],
            )
        });
        (top, nested)
    } else {
        let community = matches!(
            state.view,
            View::Groups | View::Cleanup | View::GroupCleanup
        );
        let settings = matches!(state.view, View::Settings | View::AutomationSettings);
        let top = row().gap(3.0).flex_wrap().children(
            [
                (
                    "Posts",
                    "fb-tab-posts",
                    View::Drafts,
                    !community && !settings,
                ),
                ("Community", "fb-tab-community", View::Groups, community),
                ("Settings", "Settings", View::Settings, settings),
            ]
            .into_iter()
            .map(|(label, key, view, active)| nav(label, key, active, BLUE, view)),
        );
        let sections: &[(&str, &str, View)] = if community {
            &[
                ("Posting groups", "Groups", View::Groups),
                ("Friends cleanup", "Cleanup", View::Cleanup),
                ("Groups cleanup", "GroupCleanup", View::GroupCleanup),
            ]
        } else if settings {
            &[
                ("Connections", "fb-settings-connections", View::Settings),
                (
                    "Automation",
                    "fb-settings-automation",
                    View::AutomationSettings,
                ),
            ]
        } else {
            &[
                ("Drafts", "Drafts", View::Drafts),
                ("Schedule", "Schedule", View::FacebookSchedule),
            ]
        };
        (top, Some(subnav(state, BLUE, sections)))
    };
    let badge = if !flag(&state.data.facebook["configured"]) {
        "AI setup"
    } else if str_value(&state.data.facebook["provider"]) == "gemini" {
        "Gemini ready"
    } else {
        "OpenCode ready"
    };
    let header = glass(
        row()
            .w_full()
            .items_center()
            .justify_between()
            .gap(9.0)
            .px(11.0)
            .py(8.0),
        17.0,
    )
    .child(tabs)
    .child(nav(badge, "ai-settings", false, accent, View::Settings));
    let body = match state.view {
        View::Drafts => facebook::drafts(state),
        View::FacebookSchedule => facebook::schedule(state),
        View::Groups => facebook::groups(state),
        View::Cleanup | View::GroupCleanup => facebook::cleanup(state),
        View::Settings => facebook::settings(state),
        View::AutomationSettings => facebook::automation(state),
        View::Instagram => instagram::workspace(state),
        View::InstagramSchedule => instagram::schedule_view(state),
        View::InstagramIdeas => instagram::ideas(state),
        View::InstagramPublishing => instagram::publishing(state),
        View::InstagramLeads => instagram::lead_view(state),
    };
    let status = if !state.task.is_empty() {
        state.task
    } else {
        &state.notice
    };
    let mut workspace = col()
        .h_full()
        .grow(1.0)
        .shrink()
        .min_h(0.0)
        .min_w(0.0)
        .gap(16.0)
        .child(header)
        .children(sub_tabs);
    if !status.is_empty() {
        workspace = workspace.child(
            line(
                status,
                14.0,
                if state.error && state.task.is_empty() {
                    ERROR
                } else {
                    accent
                },
            )
            .wrap(),
        );
    }
    workspace = workspace.child(
        col()
            .key("workspace-scroll")
            .w_full()
            .grow(1.0)
            .shrink()
            .min_h(0.0)
            .scroll(ScrollSpec {
                stick_bottom: false,
            })
            .child(
                body.key(format!("view-{:?}", state.view))
                    .w_full()
                    .gap(16.0)
                    .pb(24.0)
                    .transition(Transition::opacity().combined(Transition::offset(0.0, 5.0)))
                    .transition_motion(
                        Curve::tween(0.19, Easing::EASE_OUT),
                        Curve::tween(0.11, Easing::EASE_IN),
                    ),
            ),
    );
    row()
        .w_full()
        .h_full()
        .padding(16.0)
        .gap(17.0)
        .fill(color(0x0c0f18))
        .radial_gradient(
            [0.78, 0.0],
            [850.0, 590.0],
            [
                (0.0, color(0x313054).alpha(0.74)),
                (0.55, color(0x262b47).alpha(0.35)),
                (1.0, Color::TRANSPARENT),
            ],
        )
        .child(sidebar)
        .child(workspace)
}

fn main() {
    rune::set_app_id("dispatch-desktop");
    let state = State::default();
    let valid_origin = state
        .origin
        .strip_prefix("http://127.0.0.1:")
        .and_then(|port| port.parse::<u16>().ok())
        .is_some_and(|port| port != 0);
    if !valid_origin {
        eprintln!("Dispatch Desktop requires its loopback backend.");
        std::process::exit(2);
    }
    let mut spec = AppSpec::new("Dispatch Desktop", (1240.0, 850.0), State::default, view);
    spec.min_size = Some((670.0, 510.0));
    spec.setup = Some(|state, waker| state.request.set_waker(waker));
    spec.poll = Some(|state, _, tx| state.poll(tx));
    spec.scenes = &[
        ("instagram", |state| state.view = View::Instagram),
        ("ideas", |state| state.view = View::InstagramIdeas),
        ("publishing", |state| state.view = View::InstagramPublishing),
        ("schedule", |state| state.view = View::FacebookSchedule),
        ("instagram-schedule", |state| {
            state.view = View::InstagramSchedule
        }),
        ("settings", |state| state.view = View::Settings),
        ("cleanup", |state| state.view = View::Cleanup),
        ("groups", |state| state.view = View::Groups),
    ];
    let app = App::new(spec);
    let handle = app.handle();
    app.on_ready(move |_| handle.update(|state, _| state.refresh()))
        .run();
}
