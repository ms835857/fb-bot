use chrono::{Local, TimeZone};
use rune::{El, col, row};
use serde_json::{Value, json};

use crate::{Effect, State, View, ui::*};

pub fn local_date(value: f64) -> String {
    Local
        .timestamp_opt(value as i64, 0)
        .single()
        .map_or_else(String::new, |date| {
            date.format("%d %b %Y, %I:%M %p").to_string()
        })
}

pub fn drafts(state: &State) -> El {
    let data = &state.data.facebook;
    let drafts = items(&data["drafts"]);
    let count = |status| {
        drafts
            .iter()
            .filter(|draft| draft["status"] == status)
            .count()
    };
    let ideas = state
        .facebook_ideas
        .iter()
        .enumerate()
        .map(|(index, idea)| {
            let topic = str_value(&idea["topic"]).to_owned();
            let angle = str_value(&idea["angle"]).to_owned();
            panel(&topic).child(paragraph(&angle)).child(secondary(
                &format!("fb-use-idea-{index}"),
                "Write this draft",
                !state.busy,
                move |s, _| {
                    s.post(
                        "/api/generate",
                        json!({"topic":topic,"idea":angle}),
                        "Draft added for review.",
                        Effect::UseIdea(false, index),
                    );
                },
            ))
        });
    col()
        .child(hero_actions("Post queue", "Draft, review, and share Facebook posts.", BLUE, Some(row().gap(8.0).flex_wrap()
            .child(action("fb-generate", "Generate ideas", BLUE, !state.busy && flag(&data["configured"]), |s, _| {
                s.post("/api/ideas", json!({}), "Facebook ideas ready.", Effect::Ideas(false));
            }))
            .child(secondary("refresh", "Refresh", !state.busy, |s, _| s.refresh())))))
        .children(ideas)
        .child(label(format!("Drafts · {} to review · {} ready", count("review"), count("approved"))))
        .children(drafts.iter().map(|draft| draft_card(state, draft)))
        .child(panel("Write a draft")
            .child(field(state, "fb-topic", "Topic", "", 1, false))
            .child(field(state, "fb-body", "Post text", "", 4, false))
            .child(action("fb-add", "Add to queue", BLUE, !state.busy, |s, _| {
                let body = json!({"topic": s.value("fb-topic", ""), "body": s.value("fb-body", "")});
                s.post("/api/drafts", body, "Draft added for review.", Effect::Clear(vec!["fb-topic".into(), "fb-body".into()]));
            })))
}

fn draft_card(state: &State, draft: &Value) -> El {
    let id = number(&draft["id"]);
    let status = str_value(&draft["status"]);
    let title = match status {
        "review" => "Needs review",
        "approved" => "Approved",
        "pending" => "Pending group approval",
        "published" => "Published",
        "page_scheduled" => "Scheduled by Meta",
        "page_sending" => "Submitting to Meta",
        "page_check" => "Check Facebook Page",
        _ => "Skipped",
    };
    let content = str_value(&draft["body"]).to_owned();
    let destination = str_value(&draft["destination"]).to_owned();
    let destination_label = str_value(&draft["destination_label"]);
    let date = local_date(draft["created"].as_f64().unwrap_or_default());
    let date = if destination_label.is_empty() {
        date
    } else {
        format!("{date} · {destination_label}")
    };
    let mut card = panel("")
        .key(format!("fb-post-{id}"))
        .child(
            row()
                .w_full()
                .gap(8.0)
                .flex_wrap()
                .justify_between()
                .child(label(str_value(&draft["topic"])))
                .child(line(title, 13.0, BLUE)),
        )
        .child(paragraph(date));
    if status == "review" {
        let field_key = format!("fb-edit-{id}");
        let group_key = format!("fb-destination-{id}");
        let suggestion = number(&draft["suggestion"]).to_string();
        let groups = items(&state.data.facebook["groups"]);
        let default_group = if groups
            .iter()
            .any(|group| number(&group["id"]).to_string() == suggestion)
        {
            suggestion
        } else {
            "0".into()
        };
        let page = &state.data.facebook["page"];
        let page_id = str_value(&page["id"]).to_owned();
        let page_option = (!page_id.is_empty()).then(|| ("page".into(), format!("Page · {}", str_value(&page["name"]))));
        let selected = state.value(&group_key, &default_group);
        let rules = groups
            .iter()
            .find(|group| number(&group["id"]).to_string() == selected)
            .map_or("", |group| str_value(&group["rules"]));
        card = card
            .child(field(state, &field_key, "Post text", &content, 5, false))
            .child(choice(
                state,
                &group_key,
                "Destination",
                &default_group,
                std::iter::once(("0".into(), "My profile".into())).chain(
                    groups
                        .iter()
                        .map(|g| (number(&g["id"]).to_string(), str_value(&g["name"]).into())),
                ).chain(page_option),
            ));
        for note in [str_value(&draft["reason"]), rules] {
            if !note.is_empty() {
                card = card.child(paragraph(note));
            }
        }
        let mut controls = buttons();
        for (verb, caption, message) in [
            ("approve", "Approve draft", "Draft approved."),
            ("save", "Save edit", "Draft saved."),
            ("skip", "Skip", "Draft skipped."),
        ] {
            let (field_key, group_key, content, default_group) = (
                field_key.clone(),
                group_key.clone(),
                content.clone(),
                default_group.clone(),
            );
            let page_id = page_id.clone();
            controls = controls.child(action(
                &format!("fb-{verb}-{id}"),
                caption,
                if verb == "approve" { BLUE } else { MUTED },
                !state.busy,
                move |s, _| {
                    let destination = s.value(&group_key, &default_group);
                    let group = destination.parse::<u64>().unwrap_or(0);
                    let page = (destination == "page").then_some(&page_id);
                    let payload = json!({"action":verb,"body":s.value(&field_key,&content),"group":group,"page_id":page});
                    s.post(
                        format!("/api/drafts/{id}"),
                        payload,
                        message,
                        Effect::Clear(vec![field_key.clone(), group_key.clone()]),
                    );
                },
            ));
        }
        return card.child(controls);
    }
    card = card.child(line(&content, 14.0, INK).w_full().wrap().selectable(true));
    if status == "page_scheduled" {
        return card.child(page_action(state, id, "page_refresh", "Refresh publication status", "Page status refreshed."));
    }
    if status == "page_check" {
        card = card.child(paragraph("Check the Page and Scheduled posts in Meta Business Suite before recording the result or returning this post to review."))
            .child(external(&format!("fb-page-check-{id}"), "Open Meta Business Suite", "https://business.facebook.com/".into()))
            .child(page_action(state, id, "reopen", "Return to review after checking", "Draft returned to review."));
    }
    if status == "approved" {
        if draft["page_id"].is_string() {
            card = card.child(page_action(state, id, "page_publish", "Publish approved Page post now", "Page post published."));
        }
        card = card.child(
            buttons()
                .child(secondary(
                    &format!("fb-copy-{id}"),
                    "Copy post",
                    true,
                    move |s, tx| {
                        tx.copy(&content);
                        s.confirm("Approved post copied.");
                    },
                ))
                .child(external(
                    &format!("fb-open-{id}"),
                    "Open Facebook",
                    destination.clone(),
                ))
                .child(secondary(
                    &format!("fb-reopen-{id}"),
                    "Return to review",
                    !state.busy,
                    move |s, _| {
                        s.post(
                            format!("/api/drafts/{id}"),
                            json!({"action":"reopen"}),
                            "Draft returned to review.",
                            Effect::None,
                        );
                    },
                )),
        );
    }
    if ["approved", "pending", "page_check"].contains(&status) {
        let link = str_value(&draft["post_url"]);
        let field_key = format!("fb-post-url-{id}");
        card = card.child(field(
            state,
            &field_key,
            "Facebook post URL (optional)",
            link,
            1,
            false,
        ));
        let mut controls = buttons();
        for (verb, title, message) in [
            ("published", "Mark published", "Marked published."),
            (
                "pending",
                "Mark pending approval",
                "Marked pending group approval.",
            ),
        ] {
            if verb == "pending" && !(status == "approved" && destination.contains("/groups/")) {
                continue;
            }
            let (field_key, link) = (field_key.clone(), link.to_owned());
            controls = controls.child(action(
                &format!("fb-{verb}-{id}"),
                title,
                if verb == "published" { BLUE } else { MUTED },
                !state.busy,
                move |s, _| {
                    let body = json!({"action":verb,"post_url":s.value(&field_key, &link)});
                    s.post(
                        format!("/api/drafts/{id}"),
                        body,
                        message,
                        Effect::Clear(vec![field_key.clone()]),
                    );
                },
            ));
        }
        card = card.child(controls);
    } else if status == "published" && draft["post_url"].is_string() {
        card = card.child(external(
            &format!("fb-view-{id}"),
            "View post",
            str_value(&draft["post_url"]).into(),
        ));
    }
    card
}

fn page_action(state: &State, id: u64, verb: &'static str, title: &str, message: &'static str) -> El {
    action(&format!("fb-{verb}-{id}"), title, BLUE, !state.busy, move |s, _| {
        s.post(format!("/api/drafts/{id}"), json!({"action":verb}), message, Effect::None);
    })
}

pub fn schedule(state: &State) -> El {
    let mut drafts: Vec<_> = items(&state.data.facebook["drafts"])
        .iter()
        .filter(|draft| matches!(str_value(&draft["status"]), "approved" | "page_scheduled"))
        .collect();
    drafts.sort_by(|left, right| {
        left["planned_at"]
            .as_f64()
            .unwrap_or(f64::INFINITY)
            .total_cmp(&right["planned_at"].as_f64().unwrap_or(f64::INFINITY))
    });
    let mut page = col().child(hero(
        "Facebook schedule",
        "Plan when to post approved drafts in Facebook. All times are PKT.",
        BLUE,
    ));
    if drafts.is_empty() {
        return page.child(panel("No approved posts").child(secondary(
            "schedule-to-drafts",
            "Open drafts",
            true,
            |s, tx| s.switch(View::Drafts, tx),
        )));
    }
    for draft in drafts {
        let id = number(&draft["id"]);
        let planned = str_value(&draft["planned_pkt"]).to_owned();
        let key = format!("fb-plan-{id}");
        let title = str_value(&draft["topic"]);
        let body = str_value(&draft["body"]).to_owned();
        if draft["status"] == "page_scheduled" {
            page = page.child(panel(title)
                .child(paragraph(format!("{planned} PKT · Scheduled by Meta")))
                .child(paragraph(&body))
                .child(page_action(state, id, "page_refresh", "Refresh publication status", "Page status refreshed.")));
            continue;
        }
        let mut post = panel(title)
                .child(paragraph(if planned.is_empty() {
                    format!("{} · Ready to plan", str_value(&draft["destination_label"]))
                } else {
                    format!(
                        "{} PKT · {} · Post in Facebook",
                        planned,
                        str_value(&draft["destination_label"])
                    )
                }))
                .child(line(&body, 14.0, INK).w_full().wrap().selectable(true))
                .child(field(
                    state,
                    &key,
                    "Planned time in PKT (YYYY-MM-DD HH:MM)",
                    &planned,
                    1,
                    false,
                ))
                .child(
                    buttons()
                        .child(action(
                            &format!("fb-plan-save-{id}"),
                            "Save planned time",
                            BLUE,
                            !state.busy,
                            move |s, _| {
                                let data =
                                    json!({"action":"plan","planned_pkt":s.value(&key,&planned)});
                                s.post(
                                    format!("/api/drafts/{id}"),
                                    data,
                                    "Facebook posting time saved.",
                                    Effect::Clear(vec![key.clone()]),
                                );
                            },
                        ))
                        .child(secondary(
                            &format!("fb-plan-copy-{id}"),
                            "Copy caption",
                            true,
                            move |s, tx| {
                                tx.copy(&body);
                                s.confirm("Caption copied.");
                            },
                        ))
                        .child(external(
                            &format!("fb-plan-open-{id}"),
                            "Open Facebook",
                            str_value(&draft["destination"]).into(),
                        )),
                );
        if draft["page_id"].is_string() && !str_value(&draft["planned_pkt"]).is_empty() {
            post = post.child(page_action(state, id, "page_schedule", "Schedule with Meta", "Page post scheduled with Meta."));
        }
        page = page.child(post);
    }
    page
}

pub fn groups(state: &State) -> El {
    col()
        .child(hero("Groups", "Save Facebook communities and their posting rules.", BLUE))
        .child(panel("Saved groups").children(items(&state.data.facebook["groups"]).iter().map(|group| {
            col().gap(5.0)
                .child(external(&format!("group-{}", number(&group["id"])), str_value(&group["name"]), str_value(&group["url"]).into()))
                .child(paragraph(str_value(&group["rules"])))
        })))
        .child(panel("Add or update a group")
            .child(field(state, "group-name", "Group name", "", 1, false))
            .child(field(state, "group-url", "Facebook group URL", "", 1, false))
            .child(field(state, "group-rules", "Posting rules and audience", "", 3, false))
            .child(action("save-group", "Save group", BLUE, !state.busy, |s, _| {
                let body = json!({"name":s.value("group-name",""),"url":s.value("group-url",""),"rules":s.value("group-rules","")});
                s.post("/api/groups", body, "Group saved.", Effect::Clear(["group-name","group-url","group-rules"].map(str::to_owned).to_vec()));
            })))
}

pub fn cleanup(state: &State) -> El {
    let kind = state.cleanup_kind;
    let data = &state.data.cleanup;
    let term = state.value("cleanup-filter", "").trim().to_lowercase();
    let all = items(&data["cards"]);
    let matched: Vec<_> = all
        .iter()
        .enumerate()
        .filter(|(_, card)| str_value(&card["name"]).to_lowercase().contains(&term))
        .collect();
    let view = col()
        .child(hero(
            if kind == "friends" {
                "Friends cleanup"
            } else {
                "Groups cleanup"
            },
            "Scan your list, mark what to keep, then run or schedule a batch.",
            BLUE,
        ))
        .child(cleanup_controls(state, kind));
    let scan = action(
        "cleanup-scan",
        &format!("Scan {kind}"),
        BLUE,
        !state.busy,
        move |s, _| {
            s.post(
                "/api/cleanup/scan",
                json!({"kind":kind}),
                "Scan complete.",
                Effect::None,
            );
        },
    );
    let summary = if flag(&data["scanned"]) {
        format!(
            "{} results · {} marked to keep",
            all.len(),
            all.iter().filter(|card| flag(&card["kept"])).count()
        )
    } else {
        format!("Scan {kind} to load your Facebook list.")
    };
    view.child(
        panel("Keep list")
            .child(scan)
            .child(field(
                state,
                "cleanup-filter",
                "Search by name",
                "",
                1,
                false,
            ))
            .child(paragraph(summary))
            .children(matched.into_iter().map(|(index, card)| {
                let address = str_value(&card["url"]).to_owned();
                let kept = flag(&card["kept"]);
                let locked = flag(&card["locked"]);
                row()
                    .w_full()
                    .flex_wrap()
                    .justify_between()
                    .gap(6.0)
                    .child(external(
                        &format!("cleanup-open-{index}"),
                        str_value(&card["name"]),
                        address.clone(),
                    ))
                    .child(secondary(
                        &format!("cleanup-keep-{index}"),
                        if locked {
                            "Already kept"
                        } else if kept {
                            "Kept"
                        } else {
                            "Keep"
                        },
                        !locked && !state.busy,
                        move |s, _| {
                            s.post(
                                "/api/cleanup/keep",
                                json!({"kind":kind,"url":address,"keep":!kept}),
                                if kept {
                                    "Removed from the keep list."
                                } else {
                                    "Added to the keep list."
                                },
                                Effect::None,
                            );
                        },
                    ))
            })),
    )
}

fn cleanup_controls(state: &State, kind: &'static str) -> El {
    let timer = &state.data.timer;
    let status = str_value(&timer["state"]);
    let active = ["active", "running"].contains(&status);
    let running = status == "running";
    let friends = kind == "friends";
    let path = if friends {
        "/api/cleanup/timer"
    } else {
        "/api/cleanup/timer/groups"
    };
    let batch = number(&timer["batch"]);
    let note = str_value(&timer["note"]);
    let saved_keeps = number(&state.data.cleanup["saved_selections"]);
    let no_groups_kept =
        !friends && number(&state.data.cleanup["existing_keeps"]) == 0 && saved_keeps == 0;
    let eligible = items(&state.data.cleanup["cards"])
        .iter()
        .any(|card| !flag(&card["kept"]));
    let can_start = !state.busy
        && !status.is_empty()
        && !running
        && (active
            || (flag(&state.data.cleanup["scanned"]) && eligible && (!friends || saved_keeps > 0)));
    let description = match status {
        "active" => format!(
            "Next batch: {}. {} remaining · {} removed.",
            local_date(timer["next_run"].as_f64().unwrap_or_default()),
            number(&timer["pending"]),
            number(&timer["removed"])
        ),
        "running" => format!("A {kind} batch is running."),
        "done" => format!(
            "Cleanup finished. {} confirmed removals.",
            number(&timer["removed"])
        ),
        "" => "Loading cleanup timer…".into(),
        _ => format!(
            "Up to {batch} {kind} every {} hours.",
            number(&timer["hours"])
        ),
    };
    let mut timer_panel = panel("Cleanup timer").child(paragraph(description));
    if !note.is_empty() {
        timer_panel = timer_panel.child(paragraph(note));
    }
    timer_panel = timer_panel.child(
        buttons()
            .child(secondary(
                "friend-timer",
                if active {
                    "Pause cleanup"
                } else {
                    "Schedule cleanup"
                },
                active && !state.busy || can_start,
                move |s, _| {
                    if !active && no_groups_kept {
                        s.cleanup_confirm = Some("schedule");
                    } else {
                        s.post(
                            path,
                            json!({"action":if active {"pause"} else {"schedule"}}),
                            if active {
                                "Cleanup paused."
                            } else {
                                "Cleanup scheduled."
                            },
                            Effect::None,
                        );
                    }
                },
            ))
            .child(action(
                "cleanup-run-now",
                "Run cleanup now",
                BLUE,
                can_start,
                |s, _| s.cleanup_confirm = Some("run_now"),
            )),
    );
    if let Some(command) = state.cleanup_confirm {
        let message = if command == "schedule" {
            format!(
                "No groups are marked Keep. The timer can leave up to {batch} eligible groups per batch."
            )
        } else if no_groups_kept {
            format!("No groups are marked Keep. Leave up to {batch} scanned groups now?")
        } else {
            format!("Run one batch of up to {batch} {kind} now? Entries marked Keep are protected.")
        };
        timer_panel = timer_panel.child(paragraph(message))
            .child(paragraph("After a successful batch, the next run is 24 hours later if any eligible entries remain."))
            .child(buttons()
                .child(action("cleanup-confirm",if command=="schedule" {"Confirm schedule"} else {"Confirm run now"},
                    BLUE,can_start,move |s,_| {
                        s.cleanup_confirm = None;
                        s.post(path,json!({"action":command,"allow_empty":no_groups_kept}),
                            if command=="schedule" {"Cleanup scheduled."} else {"Cleanup batch started."},Effect::None);
                    }))
                .child(secondary("cleanup-cancel","Cancel",true,|s,_| s.cleanup_confirm=None)));
    }
    timer_panel
}

pub fn settings(state: &State) -> El {
    let facebook = &state.data.facebook;
    let active_provider = if flag(&facebook["configured"]) {
        str_value(&facebook["provider"])
    } else {
        "gemini"
    };
    let ai_status = if flag(&facebook["configured"]) {
        "An API key is connected for Facebook and Instagram."
    } else {
        "Connect a key to generate drafts."
    };
    let provider_link = if state.value("ai-provider", active_provider) == "gemini" {
        "https://aistudio.google.com/apikey"
    } else {
        "https://opencode.ai/console"
    };
    let active_provider = active_provider.to_owned();
    let verified = flag(&facebook["verified"]);
    let ai = if verified && !state.edit_ai_key {
        buttons()
            .child(line(
                if active_provider == "gemini" {
                    "Google Gemini verified"
                } else {
                    "OpenCode verified"
                },
                14.0,
                BLUE,
            ))
            .child(secondary(
                "replace-ai-key",
                "Change API key",
                !state.busy,
                |s, _| s.edit_ai_key = true,
            ))
    } else {
        let mut form = panel("AI provider").child(paragraph(ai_status))
            .child(choice(state, "ai-provider", "Provider", &active_provider, [
                ("gemini".into(),"Google Gemini".into()),("opencode".into(),"OpenCode".into())]))
            .child(field(state, "ai-key", "API key", "", 1, true))
            .child(buttons().child(action("save-ai", "Test and connect key", BLUE, !state.busy, move |s, _| {
                let credential = json!({"provider":s.value("ai-provider",&active_provider),"key":s.value("ai-key","")});
                s.values.remove("ai-key");
                s.post("/api/opencode/key", credential, "API key verified and saved on this laptop.", Effect::Connected(false));
            })).child(external("get-ai-key", "Get an API key", provider_link.into())));
        if verified {
            form = form.child(secondary("cancel-ai-key", "Cancel", !state.busy, |s, _| {
                s.values.remove("ai-key");
                s.edit_ai_key = false;
            }));
        }
        form
    };
    col()
        .child(hero(
            "Connections",
            "Manage access for the tools you use.",
            BLUE,
        ))
        .child(ai)
        .child(page_connection(state))
        .children((!flag(&state.data.instagram["connected"])).then(|| {
            panel("Instagram connection").child(secondary(
                "settings-instagram",
                "Open Instagram workspace",
                true,
                |s, tx| s.switch(View::InstagramPublishing, tx),
            ))
        }))
}

fn page_connection(state: &State) -> El {
    let page = &state.data.facebook["page"];
    let name = str_value(&page["name"]);
    let id = str_value(&page["id"]);
    let mut connection = panel("Facebook Page publishing");
    if !name.is_empty() {
        connection = connection.child(paragraph(format!("Connected Page · {name}")));
    }
    connection
        .child(field(state, "fb-page-id", "Facebook Page ID", id, 1, false))
        .child(field(state, "fb-page-token", "Facebook user access token", "", 1, true))
        .child(buttons()
            .child(action("fb-page-connect", "Verify and connect Page", BLUE, !state.busy, |s, _| {
                let page_id = s.value("fb-page-id", str_value(&s.data.facebook["page"]["id"])).to_owned();
                let token = s.value("fb-page-token", "").to_owned();
                s.values.remove("fb-page-token");
                s.post("/api/facebook/page", json!({"page_id":page_id,"token":token}),
                    "Facebook Page connected.", Effect::Clear(vec!["fb-page-id".into()]));
            }))
            .child(external("fb-page-graph-explorer", "Open Meta Graph API Explorer",
                "https://developers.facebook.com/tools/explorer/".into())))
}

pub fn automation(state: &State) -> El {
    let facebook = &state.data.facebook;
    let config = &facebook["settings"];
    let hours = number(&config["hours"]);
    let brief = str_value(&config["brief"]).to_owned();
    let hours_text = hours.to_string();
    let mut schedule = if hours > 0 && flag(&facebook["configured"]) {
        format!(
            "Next draft due {}",
            local_date(config["last_attempt"].as_f64().unwrap_or_default() + hours as f64 * 3600.0)
        )
    } else {
        "Draft schedule paused.".into()
    };
    let error = str_value(&config["error"]);
    if !error.is_empty() {
        schedule.push(' ');
        schedule.push_str(error);
    }
    let desktop = &state.data.desktop;
    let autostart = flag(&desktop["autostart"]);
    col()
        .child(hero(
            "Automation",
            "Set draft cadence and local startup behavior.",
            BLUE,
        ))
        .child(
            panel("Draft settings")
                .child(paragraph(schedule))
                .child(field(
                    state,
                    "fb-brief",
                    "Dispatch services and writing style",
                    &brief,
                    3,
                    false,
                ))
                .child(field(
                    state,
                    "fb-hours",
                    "Hours between drafts (0 pauses)",
                    &hours_text,
                    1,
                    false,
                ))
                .child(action(
                    "save-draft-settings",
                    "Save settings",
                    BLUE,
                    !state.busy,
                    move |s, _| {
                        let hours = s.value("fb-hours", &hours_text).trim().parse::<u64>();
                        let Ok(hours) = hours else {
                            s.error = true;
                            s.notice = "Enter a whole number of hours.".into();
                            return;
                        };
                        let body = json!({"brief":s.value("fb-brief",&brief),"hours":hours});
                        s.post(
                            "/api/settings",
                            body,
                            "Draft settings saved.",
                            Effect::Clear(vec!["fb-hours".into(), "fb-brief".into()]),
                        );
                    },
                )),
        )
        .child(
            panel("Desktop scheduler")
                .child(paragraph(if autostart {
                    "Scheduler startup is enabled."
                } else {
                    "Saved queues are available when the backend starts."
                }))
                .child(secondary(
                    "desktop-autostart",
                    if autostart {
                        "Disable startup at sign-in"
                    } else {
                        "Start scheduler at sign-in"
                    },
                    !state.busy && flag(&desktop["can_configure"]),
                    move |s, _| {
                        s.post(
                            "/api/desktop",
                            json!({"autostart":!autostart}),
                            "Desktop startup setting saved.",
                            Effect::None,
                        );
                    },
                )),
        )
}
