use std::process::{Command, Stdio};

use rune::{El, Tx, col, file_dialog::FileDialogOptions, row};
use serde_json::{Value, json};

use crate::{Effect, State, ui::*};

const SERVICES: [&str; 3] = [
    "Portfolio websites",
    "CV and LinkedIn",
    "SaaS and automation",
];
const ZONES: [(&str, &str); 4] = [
    ("America/New_York", "Eastern"),
    ("America/Chicago", "Central"),
    ("America/Denver", "Mountain"),
    ("America/Los_Angeles", "Pacific"),
];
const STAGES: [&str; 6] = ["New", "Qualified", "Booked", "Proposed", "Won", "Closed"];

pub fn workspace(state: &State) -> El {
    let data = &state.data.instagram;
    let posts = items(&data["posts"]);
    let connected = flag(&data["connected"]);
    let mut page = col().child(hero_actions(
        "Digital Handyman",
        "Write, review and schedule your own Reels.",
        PINK,
        Some(action(
            "ig-compose",
            if state.compose_ig {
                "Close composer"
            } else {
                "New Reel"
            },
            PINK,
            true,
            |s, tx| {
                s.compose_ig = !s.compose_ig;
                tx.animated();
                if s.compose_ig {
                    tx.scroll_into_view("ig-manual-composer");
                }
            },
        )),
    ));
    if state.compose_ig {
        page = page.child(panel("Write your own Reel")
            .key("ig-manual-composer").transition(rune::Transition::opacity())
            .child(field(state, "ig-manual-topic", "Title", "", 1, false))
            .child(choice(state, "ig-manual-audience", "Service", SERVICES[0], options(&SERVICES)))
            .child(field(state, "ig-manual-caption", "Caption and hashtags", "", 4, false))
            .child(action("ig-create-manual","Save manual draft",PINK,!state.busy,|s,_| {
                let draft = json!({"topic":s.value("ig-manual-topic",""),
                    "audience":s.value("ig-manual-audience",SERVICES[0]),"caption":s.value("ig-manual-caption","")});
                s.post("/api/instagram/manual",draft,"Draft saved. Attach your MP4 when ready.",Effect::ManualReel);
            })));
    }
    page.child(
        buttons()
            .justify_between()
            .child(label("Reel drafts and history"))
            .child(secondary(
                "ig-sample",
                "Load sample Reel",
                !state.busy,
                |s, _| {
                    s.post(
                        "/api/instagram/sample",
                        json!({}),
                        "Sample Reel is ready for review.",
                        Effect::None,
                    );
                },
            )),
    )
    .children(posts.iter().map(|post| post_card(state, post, connected)))
}

pub fn schedule_view(state: &State) -> El {
    let data = &state.data.instagram;
    let posts = items(&data["posts"]);
    let awake = flag(&data["awake"]);
    let connected = flag(&data["connected"]);
    let mut schedule = panel("Scheduled Reels").child(paragraph(if !connected {
        "Connect Instagram to enable automatic publishing."
    } else if !awake {
        "The scheduler is paused. Wake it from Publishing when ready."
    } else {
        "Automatic publishing is active."
    }));
    let mut queue: Vec<_> = posts.iter().filter(|p| p["state"] == "approved").collect();
    queue.sort_by_key(|post| {
        let time = post["scheduled_pkt"]
            .as_str()
            .unwrap_or_else(|| str_value(&post["planned_pkt"]));
        (time.is_empty(), time)
    });
    if queue.is_empty() {
        schedule = schedule.child(paragraph(
            "Approve a Reel with an attached MP4 to add it to the queue.",
        ));
    }
    for post in queue {
        let id = number(&post["id"]);
        let planned = str_value(&post["planned_pkt"]);
        let detail = if post["delivery"] == "manual" {
            if planned.is_empty() {
                "Add music in Instagram · No planned time".into()
            } else {
                format!("{planned} PKT · Post in Instagram")
            }
        } else {
            let due = if flag(&post["due"]) && connected {
                if awake {
                    " · Due now"
                } else {
                    " · Due on Wake up"
                }
            } else {
                ""
            };
            format!(
                "{} PKT · {} · Automatic{due}",
                str_value(&post["scheduled_pkt"]),
                str_value(&post["scheduled_us"])
            )
        };
        schedule = schedule.child(
            col()
                .gap(6.0)
                .child(label(str_value(&post["topic"])))
                .child(paragraph(detail))
                .child(paragraph(
                    post["audio_title"]
                        .as_str()
                        .map_or(String::new(), |title| format!("Audio · {title}")),
                ))
                .child(paragraph(str_value(&post["caption"])))
                .child(secondary(
                    &format!("ig-schedule-open-{id}"),
                    "Open Reel",
                    true,
                    move |s, tx| {
                        s.switch(crate::View::Instagram, tx);
                        tx.scroll_into_view(format!("ig-post-{id}"));
                    },
                )),
        );
    }

    col()
        .child(hero(
            "Instagram schedule",
            "Review upcoming Reels and posting times in Pakistan and the US.",
            PINK,
        ))
        .child(schedule)
}

pub fn ideas(state: &State) -> El {
    let mut page = col().child(hero("Studio ideas", "Ask for ideas when you need them. Review the angle, hashtags and audio before writing.", PINK))
        .child(panel("Generate ideas")
            .child(choice(state,"ig-audience","Service",SERVICES[0],options(&SERVICES)))
            .child(field(state,"ig-reference","Recent tracks, hashtags or Reel links you saw (optional)","",3,false))
            .child(paragraph("Gemini can match ideas to Meta’s trending music. Share any hashtags you saw in Instagram for context. Suggested tags are based on relevance."))
            .child(buttons()
                .child(action("ig-ideas", "Generate Instagram ideas", PINK, !state.busy && flag(&state.data.instagram["ai"]), |s,_| {
                    let audience = s.value("ig-audience",SERVICES[0]).to_owned();
                    let reference = s.value("ig-reference","").to_owned();
                    s.instagram_context = (audience.clone(), reference.clone());
                    s.post("/api/instagram/ideas",json!({"audience":audience,"reference":reference}),
                        "Instagram ideas ready.",Effect::Ideas(true));
                }))
                .child(external("ig-trends-link", "Check audio and trends in Instagram", "https://www.instagram.com/reels/".into()))));
    let mut templates = panel("Reel templates")
        .child(field(state, "ig-template-topic", "Reel title", "", 1, false));
    for template in items(&state.data.instagram["templates"]) {
        let id = str_value(&template["id"]).to_owned();
        templates = templates.child(col().gap(5.0)
            .child(label(str_value(&template["name"])))
            .child(paragraph(str_value(&template["script"])))
            .child(secondary(&format!("ig-template-{id}"), "Create draft",
                !state.busy && !state.value("ig-template-topic", "").trim().is_empty(), move |s, tx| {
                    let data = json!({"topic":s.value("ig-template-topic",""),"template":id});
                    s.switch(crate::View::Instagram, tx);
                    s.post("/api/instagram/template", data, "Template draft saved.", Effect::ManualReel);
                })));
    }
    page = page.child(templates);
    if !flag(&state.data.instagram["ai"]) {
        page = page.child(secondary(
            "ig-ideas-connect",
            "Connect Gemini",
            true,
            |s, tx| s.switch(crate::View::Settings, tx),
        ));
    }
    for (index, idea) in state.instagram_ideas.iter().enumerate() {
        let topic = str_value(&idea["topic"]).to_owned();
        let angle = str_value(&idea["angle"]).to_owned();
        let mut card = panel(&topic).child(paragraph(&angle));
        for (label, source) in [
            ("Suggested hashtags", "hashtags"),
            ("Audio recommendation", "audio"),
        ] {
            let info = str_value(&idea[source]);
            if !info.is_empty() {
                card = card.child(
                    col()
                        .gap(4.0)
                        .child(line(label, 13.0, PINK))
                        .child(paragraph(info)),
                );
            }
        }
        let track_id = str_value(&idea["track"]["id"]).to_owned();
        if let Some(title) = idea["track"]["title"].as_str() {
            card = card.child(paragraph(format!(
                "Trending music from Meta · {title} · {}",
                str_value(&idea["track"]["artist"])
            )));
        }
        page = page.child(card.child(action(
            &format!("ig-write-{index}"),
            "Write Instagram draft",
            PINK,
            !state.busy,
            move |s, _| {
                let (audience, reference) = &s.instagram_context;
                let body =
                    json!({"topic":topic,"angle":angle,"audience":audience,"reference":reference,"audio_id":track_id});
                s.post(
                    "/api/instagram/draft",
                    body,
                    "Instagram draft saved.",
                    Effect::UseIdea(true, index),
                );
            },
        )));
    }
    if !state.instagram_audio_status.is_empty() {
        page = page.child(paragraph(&state.instagram_audio_status));
    }
    page
}

pub fn publishing(state: &State) -> El {
    let data = &state.data.instagram;
    let settings = &data["settings"];
    let connected = flag(&data["connected"]);
    let awake = flag(&data["awake"]);
    let timezone = settings["timezone"]
        .as_str()
        .unwrap_or("America/New_York")
        .to_owned();
    let post_at = settings["post_at"].as_str().unwrap_or("13:00").to_owned();
    let account = if connected && !state.edit_ig_token {
        buttons()
            .child(line("@dev_handyman verified", 14.0, PINK))
            .child(secondary(
                "replace-ig-token",
                "Change token",
                !state.busy,
                |s, _| s.edit_ig_token = true,
            ))
    } else {
        let mut form = panel("Instagram connection")
            .child(field(
                state,
                "ig-token",
                "Instagram publishing token",
                "",
                1,
                true,
            ))
            .child(
                buttons()
                    .child(action(
                        "ig-connect",
                        "Verify and connect",
                        PINK,
                        !state.busy,
                        |s, _| {
                            let token = json!({"token":s.value("ig-token","")});
                            s.values.remove("ig-token");
                            s.post(
                                "/api/instagram/connect",
                                token,
                                "Publishing access verified for @dev_handyman. Token saved.",
                                Effect::Connected(true),
                            );
                        },
                    ))
                    .child(external(
                        "token-meta",
                        "Get a token in Meta",
                        "https://developers.facebook.com/apps/2321515375373367/".into(),
                    )),
            )
            .child(paragraph(
                "API setup with Unified login → Generate access tokens",
            ));
        if connected {
            form = form.child(secondary(
                "cancel-ig-token",
                "Cancel",
                !state.busy,
                |s, _| {
                    s.values.remove("ig-token");
                    s.edit_ig_token = false;
                },
            ));
        }
        form
    };
    col().child(hero_actions("Publishing", "Set the daily time and control the automatic Reel queue.", PINK,
        Some(action("ig-wake",if awake {"Pause"} else {"Wake up"},PINK,connected && !state.busy,move |s,_| {
            s.post("/api/instagram/wake",json!({"awake":!awake}),if awake {"Scheduler paused."} else {"Scheduler awake."},Effect::None);
        }))))
        .child(account)
        .child(panel("Daily schedule")
            .child(paragraph(if awake { "Scheduler awake" } else { "Scheduler paused" }))
            .child(paragraph(str_value(&settings["note"])))
            .child(paragraph(format!("{} {} PKT · {}",
                if flag(&settings["slot_due"]) { "Eligible since" } else { "Next slot" },
                str_value(&settings["slot_pkt"]), str_value(&settings["slot_us"]))))
            .child(choice(state,"ig-zone","US time zone",&timezone,ZONES.map(|(id,label)| (id.into(),label.into()))))
            .child(field(state,"ig-time","Daily publish time (24-hour HH:MM)",&post_at,1,false))
            .child(action("ig-save-schedule","Save schedule",PINK,!state.busy,move |s,_| {
                let schedule = json!({"timezone":s.value("ig-zone",&timezone),"post_at":s.value("ig-time",&post_at)});
                s.post("/api/instagram/settings",schedule,"Instagram schedule saved.",Effect::Clear(vec!["ig-zone".into(),"ig-time".into()]));
            })))
}

pub fn lead_view(state: &State) -> El {
    col()
        .child(hero(
            "Lead tracking",
            "Track conversations and which Reels brought them in.",
            PINK,
        ))
        .child(leads(state, items(&state.data.instagram["posts"])))
        .child(performance(state))
}

fn performance(state: &State) -> El {
    let data = &state.data.instagram;
    let mut view = panel("Reel performance");
    let published = items(&data["posts"]).iter().filter(|post| post["state"] == "published");
    if published.clone().next().is_none() {
        return view.child(paragraph("Published Reels will appear here."));
    }
    for post in published {
        let id = number(&post["id"]);
        let stats = &post["insights"];
        let leads = items(&data["leads"]).iter().filter(|lead| lead["post_id"] == post["id"]);
        let count = leads.clone().count();
        let won = leads.filter(|lead| lead["state"] == "Won").count();
        let metrics = [
            ("reach", "Reach"), ("views", "Views"), ("likes", "Likes"),
            ("comments", "Comments"), ("shares", "Shares"), ("saved", "Saves"),
            ("profile_visits", "Profile visits"),
        ].into_iter().filter_map(|(key, label)| stats[key].as_u64().map(|value| format!("{label} {value}")))
            .collect::<Vec<_>>().join(" · ");
        let mut card = col().gap(6.0)
            .child(label(str_value(&post["topic"])))
            .child(paragraph(format!("{count} linked inquiries · {won} won")));
        if metrics.is_empty() {
            card = card.child(paragraph("No Insights saved."));
        } else {
            card = card.child(paragraph(metrics))
                .child(paragraph(format!("Updated {} PKT", str_value(&stats["updated_pkt"]))));
        }
        view = view.child(card.child(secondary(&format!("ig-insights-{id}"), "Refresh Insights",
            !state.busy && flag(&data["connected"]), move |s, _| {
                s.post("/api/instagram/insights", json!({"id":id}), "Insights refreshed.", Effect::None);
            })));
    }
    view
}

fn post_card(state: &State, post: &Value, connected: bool) -> El {
    let id = number(&post["id"]);
    let status = str_value(&post["state"]);
    let media = flag(&post["has_media"]);
    let caption = str_value(&post["caption"]).to_owned();
    let delivery = post["delivery"].as_str().unwrap_or("api").to_owned();
    let track = str_value(&post["audio_id"]).to_owned();
    let track_volume = post["audio_volume"].as_u64().unwrap_or(30).to_string();
    let status_text = match status {
        "approved" => "Approved",
        "publishing" => "Publishing",
        "review" => "Check Instagram",
        "published" => "Published",
        _ => "Needs approval",
    };
    let mut card = panel("")
        .key(format!("ig-post-{id}"))
        .child(
            row()
                .w_full()
                .flex_wrap()
                .gap(9.0)
                .justify_between()
                .child(label(str_value(&post["topic"])))
                .child(line(status_text, 13.0, PINK)),
        )
        .child(paragraph(str_value(&post["audience"])));
    if let Some(title) = post["audio_title"].as_str() {
        card = card.child(paragraph(format!(
            "Instagram audio · {title} · {track_volume}%"
        )));
    }
    let mut media_actions = buttons().child(secondary(
        &format!("ig-preview-{id}"),
        "Preview Reel",
        media,
        move |s, tx| preview(s, tx, id),
    ));
    if !str_value(&post["script"]).is_empty() || !str_value(&post["audio"]).is_empty() {
        media_actions = media_actions.child(secondary(
            &format!("ig-notes-{id}"),
            "Script and audio notes",
            true,
            move |s, _| {
                s.expanded_ig = if s.expanded_ig == Some(id) {
                    None
                } else {
                    Some(id)
                };
            },
        ));
    }
    card = card.child(media_actions);
    if state.expanded_ig == Some(id) {
        card = card
            .child(paragraph(str_value(&post["script"])))
            .child(paragraph(str_value(&post["audio"])));
    }
    if status == "draft" {
        let key = format!("ig-caption-{id}");
        let script_key = format!("ig-script-{id}");
        let script = str_value(&post["script"]).to_owned();
        let delivery_key = format!("ig-delivery-{id}");
        let track_key = format!("ig-track-{id}");
        let volume_key = format!("ig-volume-{id}");
        let approves_track = state.value(&delivery_key, &delivery) == "api"
            && !state.value(&track_key, &track).is_empty();
        let upload_key = key.clone();
        let upload_caption = caption.clone();
        let mut controls = buttons().child(secondary(
            &format!("ig-upload-{id}"),
            if media { "Replace MP4" } else { "Attach MP4" },
            !state.busy,
            move |s, tx| {
                let caption = s.value(&upload_key, &upload_caption).to_owned();
                let save_caption = caption != upload_caption;
                let options = FileDialogOptions {
                    title: "Choose a Reel MP4".into(),
                    ..Default::default()
                }
                .filter("MP4 video", &["mp4"]);
                tx.pick_file::<State>(options, move |s, selection, _| match selection {
                    Ok(Some(handle)) => {
                        if let Some(path) = handle.path() {
                            s.upload(id, path.to_owned(), save_caption.then_some(caption));
                        } else {
                            s.error = true;
                            s.notice = "Select an MP4 stored on this laptop.".into();
                        }
                    }
                    Ok(None) => {}
                    Err(error) => {
                        s.error = true;
                        s.notice = error.to_string();
                    }
                });
            },
        ));
        for (verb, title, message) in [
            ("save", "Save draft", "Draft saved."),
            (
                "approve",
                if approves_track {
                    "Approve caption, video and audio"
                } else {
                    "Approve caption and video"
                },
                "Caption and video approved.",
            ),
        ] {
            let script_key = script_key.clone();
            let script = script.clone();
            let (key, caption, delivery_key, delivery, track_key, track, volume_key, track_volume) = (
                key.clone(),
                caption.clone(),
                delivery_key.clone(),
                delivery.clone(),
                track_key.clone(),
                track.clone(),
                volume_key.clone(),
                track_volume.clone(),
            );
            controls = controls.child(action(
                &format!("ig-{verb}-{id}"),
                title,
                if verb == "approve" { PINK } else { MUTED },
                !state.busy && (verb != "approve" || media),
                move |s, _| {
                    let mode = s.value(&delivery_key,&delivery);
                    let track = s.value(&track_key,&track);
                    let volume = s.value(&volume_key,&track_volume).trim().parse::<u64>().ok();
                    let body = json!({"action":verb,"caption":s.value(&key,&caption),"delivery":mode,
                        "audio_id":track,"audio_volume":volume,"script":s.value(&script_key,&script)});
                    s.post(
                        format!("/api/instagram/post/{id}"),
                        body,
                        message,
                        Effect::Clear(vec![key.clone(),delivery_key.clone(),track_key.clone(),volume_key.clone(),script_key.clone()]),
                    );
                },
            ));
        }
        card = card
            .child(field(state, &script_key, "Shot plan", &script, 4, false))
            .child(field(state, &key, "Caption", &caption, 4, false))
            .child(choice(
                state,
                &delivery_key,
                "Publishing method",
                &delivery,
                [
                    ("api".into(), "Automatic in Dispatch".into()),
                    ("manual".into(), "Add music in Instagram".into()),
                ],
            ));
        if state.value(&delivery_key, &delivery) == "api" {
            card = card.child(track_picker(state, post, id, connected));
        }
        card = card.child(controls);
    } else {
        card = card.child(line(&caption, 14.0, INK).w_full().wrap().selectable(true));
    }
    if status == "approved" {
        if delivery == "manual" {
            card = card.child(music_handoff(state, post, caption));
        } else {
            let publish = if connected {
                post_action(
                    id,
                    "publish",
                    "Publish approved Reel now",
                    "Instagram confirmed publication.",
                    PINK,
                    !state.busy,
                )
            } else {
                action(
                    &format!("ig-connect-{id}"),
                    "Connect Instagram to publish",
                    PINK,
                    true,
                    |s, tx| {
                        s.switch(crate::View::InstagramPublishing, tx);
                        tx.focus_when_shown("ig-token", true);
                    },
                )
            };
            card = card.child(publish);
        }
        card = card.child(post_action(
            id,
            "reopen",
            "Return to draft",
            "Returned to draft.",
            MUTED,
            !state.busy,
        ));
    }
    if status == "review" {
        card = card.child(post_action(
            id,
            "reconcile",
            "Check publish status",
            "Post status checked.",
            MUTED,
            !state.busy,
        ));
    }
    let result = str_value(&post["result"]);
    if !result.is_empty() {
        card = card.child(paragraph(result));
    }
    let published_id = str_value(&post["published_id"]);
    if !published_id.is_empty() {
        card = card.child(paragraph(format!("Instagram media ID {published_id}")));
    }
    if let Some(url) = post["external_url"].as_str() {
        card = card.child(external(
            &format!("ig-view-{id}"),
            "View in Instagram",
            url.into(),
        ));
    }
    card
}

fn track_picker(state: &State, post: &Value, id: u64, connected: bool) -> El {
    let open = state.audio_picker == Some(id);
    let mut editor = col().gap(8.0).child(secondary(
        &format!("ig-pick-audio-{id}"),
        if open {
            "Hide audio picker"
        } else {
            "Choose Instagram audio"
        },
        connected,
        move |s, tx| {
            s.audio_picker = if s.audio_picker == Some(id) {
                None
            } else {
                Some(id)
            };
            tx.animated();
        },
    ));
    if !open {
        return editor;
    }
    let track_key = format!("ig-track-{id}");
    let volume_key = format!("ig-volume-{id}");
    let stored = str_value(&post["audio_id"]);
    let selected = state.value(&track_key, stored);
    let selected_asset = state
        .instagram_tracks
        .iter()
        .find(|asset| asset["id"] == selected);
    let results = state.instagram_tracks.len();
    let track_buttons = state.instagram_tracks.iter().map(|asset| {
        let asset_id = str_value(&asset["id"]).to_owned();
        let track_key = track_key.clone();
        let title = str_value(&asset["title"]);
        let artist = str_value(&asset["artist"]);
        let used = selected == asset_id;
        let mut track = col().gap(3.0).min_w(0.0).shrink().child(label(title));
        if !artist.is_empty() {
            track = track.child(paragraph(artist));
        }
        buttons()
            .justify_between()
            .gap(12.0)
            .child(track)
            .child(secondary(
                &format!("ig-use-track-{id}-{asset_id}"),
                if used { "Selected" } else { "Use track" },
                !used && !state.busy,
                move |s, _| {
                    s.set(&track_key, &asset_id);
                },
            ))
    });
    editor = editor.child(panel("Instagram audio catalog").key(format!("ig-audio-editor-{id}"))
        .transition(rune::Transition::opacity())
        .child(choice(state,"ig-audio-type","Browse","music",[
            ("music".into(),"Music".into()),("original_sound".into(),"Original sounds".into())]))
        .child(field(state,"ig-audio-search","Search by title or artist (optional)","",1,false))
        .child(secondary(&format!("ig-load-audio-{id}"),"Load Instagram audio",!state.busy,move |s,_| {
            let data = json!({"audio_type":s.value("ig-audio-type","music"),"search":s.value("ig-audio-search","")});
            s.post("/api/instagram/audio",data,"Instagram audio catalog loaded.",Effect::Audio(id));
        }))
        .child(paragraph("Leave the search blank for trending tracks. Meta adds the selected track at publication."))
        .child(col().key(format!("ig-audio-results-{id}")).w_full().gap(10.0)
            .child(label(if results == 0 { "Audio results".into() } else { format!("Audio results · {results} tracks") }))
            .child(paragraph(if results == 0 && state.instagram_audio_status.is_empty() {
                "Load Instagram audio to see tracks."
            } else { &state.instagram_audio_status }))
            .children(track_buttons)));
    if !selected.is_empty() {
        let selected_title = selected_asset.map_or(str_value(&post["audio_title"]), |asset| {
            str_value(&asset["title"])
        });
        let unselect = track_key.clone();
        editor = editor.child(
            buttons()
                .child(line(
                    format!("Selected audio · {selected_title}"),
                    14.0,
                    PINK,
                ))
                .child(secondary(
                    &format!("ig-clear-track-{id}"),
                    "Keep MP4 audio only",
                    !state.busy,
                    move |s, _| s.set(&unselect, ""),
                )),
        );
        let volume = post["audio_volume"].as_u64().unwrap_or(30).to_string();
        editor = editor.child(field(
            state,
            &volume_key,
            "Instagram track volume (1–100)",
            &volume,
            1,
            false,
        ));
        if let Some(link) = selected_asset.and_then(|asset| asset["preview"].as_str()) {
            editor = editor.child(external(
                &format!("ig-listen-{id}"),
                "Listen to track",
                link.into(),
            ));
        }
    }
    editor
}

fn music_handoff(state: &State, post: &Value, caption: String) -> El {
    let id = number(&post["id"]);
    let plan_key = format!("ig-plan-{id}");
    let link_key = format!("ig-link-{id}");
    let planned = str_value(&post["planned_pkt"]).to_owned();
    col().gap(10.0)
        .child(label("Add music in Instagram"))
        .child(paragraph("Save the MP4 and copy the caption. Add the track in Instagram’s Reel editor, then post or schedule it there."))
        .child(buttons()
            .child(secondary(&format!("ig-export-{id}"),"Save Reel MP4",!state.busy,move |_,tx| export_reel(tx,id)))
            .child(secondary(&format!("ig-copy-{id}"),"Copy caption",true,move |s,tx| {
                tx.copy(&caption);
                s.confirm("Caption copied.");
            }))
            .child(external(&format!("ig-open-{id}"),"Open Instagram","https://www.instagram.com/".into())))
        .child(field(state,&plan_key,"Planned time in PKT (YYYY-MM-DD HH:MM)",&planned,1,false))
        .child(secondary(&format!("ig-plan-save-{id}"),"Save planned time",!state.busy,move |s,_| {
            let data = json!({"action":"plan","planned_pkt":s.value(&plan_key,&planned)});
            s.post(format!("/api/instagram/post/{id}"),data,"Instagram posting time saved.",Effect::Clear(vec![plan_key.clone()]));
        }))
        .child(field(state,&link_key,"Published Reel link (optional)","",1,false))
        .child(secondary(&format!("ig-record-{id}"),"Record as published",!state.busy,move |s,_| {
            let data = json!({"action":"record","external_url":s.value(&link_key,"")});
            s.post(format!("/api/instagram/post/{id}"),data,"Instagram publication recorded.",Effect::Clear(vec![link_key.clone()]));
        }))
}

fn export_reel(tx: &mut Tx, id: u64) {
    let options = FileDialogOptions {
        title: "Save a copy of the Reel".into(),
        file_name: Some(format!("dispatch-reel-{id}.mp4")),
        ..Default::default()
    }
    .filter("MP4 video", &["mp4"]);
    tx.pick_save_file::<State>(options, move |s, selection, _| match selection {
        Ok(Some(handle)) => {
            if let Some(path) = handle.path() {
                s.download_reel(id, path.to_owned());
            } else {
                s.error = true;
                s.notice = "Choose a local save location.".into();
            }
        }
        Ok(None) => {}
        Err(error) => {
            s.error = true;
            s.notice = error.to_string();
        }
    });
}

fn post_action(
    id: u64,
    verb: &'static str,
    title: &str,
    message: &'static str,
    tint: u32,
    enabled: bool,
) -> El {
    action(
        &format!("ig-{verb}-{id}"),
        title,
        tint,
        enabled,
        move |s, _| {
            s.post(
                format!("/api/instagram/post/{id}"),
                json!({"action":verb}),
                message,
                Effect::None,
            );
        },
    )
}

fn preview(state: &mut State, tx: &mut Tx, id: u64) {
    let url = format!("{}/api/instagram/video/{id}", state.origin);
    #[cfg(target_os = "linux")]
    if let Ok(mut player) = Command::new("vlc")
        .args(["--play-and-exit", &url])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    {
        let _ = rune::task::spawn("reel-preview", move || {
            let _ = player.wait();
        });
        return;
    }
    if tx.open_url(&url).is_err() {
        state.error = true;
        state.notice = "Could not open the Reel preview.".into();
    }
}

fn leads(state: &State, posts: &[Value]) -> El {
    let sources = std::iter::once(("".into(), "Unknown".into())).chain(
        posts
            .iter()
            .filter(|post| post["state"] == "published")
            .map(|post| {
                (
                    number(&post["id"]).to_string(),
                    str_value(&post["topic"]).to_owned(),
                )
            }),
    );
    panel("Lead tracking")
        .child(field(state,"lead-inquiry","Inquiry or project","",1,false))
        .child(choice(state,"lead-audience","Service",SERVICES[0],options(&SERVICES)))
        .child(choice(state,"lead-source","Source post","",sources))
        .child(action("ig-add-lead","Add lead",PINK,!state.busy,|s,_| {
            let body = json!({"inquiry":s.value("lead-inquiry",""),"audience":s.value("lead-audience",SERVICES[0]),
                "post_id":s.value("lead-source","").parse::<u64>().ok(),"state":"New"});
            s.post("/api/instagram/lead",body,"Lead saved.",Effect::Clear(["lead-inquiry","lead-audience","lead-source"].map(str::to_owned).to_vec()));
        }))
        .children(items(&state.data.instagram["leads"]).iter().map(|lead| {
            let id = number(&lead["id"]);
            let stage = str_value(&lead["state"]).to_owned();
            let key = format!("lead-stage-{id}");
            let source = posts.iter().find(|post| post["id"] == lead["post_id"]).map(|post| str_value(&post["topic"]));
            let summary = match source {
                Some(topic) => format!("{} · {}",str_value(&lead["audience"]),topic),
                None => str_value(&lead["audience"]).into(),
            };
            col().w_full().gap(7.0)
                .child(label(str_value(&lead["inquiry"]))).child(paragraph(summary))
                .child(choice(state,&key,"Stage",&stage,options(&STAGES)))
                .child(secondary(&format!("save-lead-{id}"),"Save stage",!state.busy && state.value(&key,&stage) != stage,move |s,_| {
                    let body = json!({"id":id,"state":s.value(&key,&stage)});
                    s.post("/api/instagram/lead",body,"Lead stage updated.",Effect::Clear(vec![key.clone()]));
                }))
        }))
}
