use rune::{Color, El, TextEdit, TextStyle, Tx, col, el, row, text, text_input};
use serde_json::Value;

use crate::{State, View};

pub const INK: u32 = 0xf4f5fb;
pub const MUTED: u32 = 0xa8adc4;
pub const BLUE: u32 = 0xa9d9ff;
pub const PINK: u32 = 0xe0c4ff;
pub const ERROR: u32 = 0xffbdcc;
const BORDER: u32 = 0x969fb9;

pub fn color(value: u32) -> Color {
    let component = |shift: u32| {
        let scaled = ((value >> shift) & 255) as f32 / 255.0;
        if scaled <= 0.04045 {
            scaled / 12.92
        } else {
            ((scaled + 0.055) / 1.055).powf(2.4)
        }
    };
    Color {
        r: component(16),
        g: component(8),
        b: component(0),
        a: 1.0,
    }
}

pub fn line(value: impl Into<String>, size: f32, shade: u32) -> El {
    text(value)
        .font(
            TextStyle::new(size, if size >= 17.0 { 620.0 } else { 400.0 })
                .tracking(if size >= 17.0 { -0.28 } else { 0.0 }),
        )
        .color(color(shade))
}

pub fn paragraph(value: impl Into<String>) -> El {
    line(value, 14.0, MUTED).w_full().wrap()
}
pub fn label(value: impl Into<String>) -> El {
    line(value, 18.0, INK).wrap()
}

pub fn glass(element: El, radius: f32) -> El {
    element
        .radius(radius)
        .backdrop_blur(16.0)
        .fill(color(0x181e2d).alpha(0.78))
        .border(1.0, color(BORDER).alpha(0.19))
}

pub fn panel(name: &str) -> El {
    let body = col()
        .w_full()
        .gap(13.0)
        .padding(21.0)
        .radius(19.0)
        .fill(color(0x141823).alpha(0.91))
        .border(1.0, color(BORDER).alpha(0.16));
    if name.is_empty() {
        body
    } else {
        body.child(label(name))
    }
}

pub fn hero(name: &str, description: &str, accent: u32) -> El {
    hero_actions(name, description, accent, None)
}

pub fn hero_actions(name: &str, description: &str, accent: u32, actions: Option<El>) -> El {
    let mut banner = row()
        .w_full()
        .gap(17.0)
        .flex_wrap()
        .items_center()
        .justify_between()
        .min_h(145.0)
        .padding(26.0)
        .radius(22.0)
        .fill(color(0x161b2b))
        .radial_gradient(
            [0.95, 0.04],
            [510.0, 240.0],
            [
                (0.0, color(accent).alpha(0.22)),
                (0.55, color(accent).alpha(0.07)),
                (1.0, Color::TRANSPARENT),
            ],
        )
        .border(1.0, color(accent).alpha(0.18))
        .child(
            col()
                .gap(7.0)
                .min_w(0.0)
                .shrink()
                .child(
                    text(name)
                        .font(TextStyle::new(39.0, 650.0).tracking(-1.35))
                        .color(color(INK)),
                )
                .child(line(description, 15.0, MUTED).wrap()),
        );
    if let Some(actions) = actions {
        banner = banner.child(actions);
    }
    banner
}

pub fn buttons() -> El {
    row().w_full().gap(7.0).flex_wrap().items_center()
}

pub fn action(
    key: &str,
    title: &str,
    accent: u32,
    enabled: bool,
    press: impl Fn(&mut State, &mut Tx) + 'static,
) -> El {
    let main = matches!(accent, BLUE | PINK);
    let fill = if main {
        color(accent).alpha(if enabled { 1.0 } else { 0.12 })
    } else {
        color(0x252a3a).alpha(if enabled { 0.85 } else { 0.4 })
    };
    let ink = if main && enabled {
        0x101b2d
    } else if enabled {
        INK
    } else {
        MUTED
    };
    let button = el()
        .key(key)
        .role("button")
        .label(title)
        .disabled(!enabled)
        .h(38.0)
        .px(13.0)
        .self_start()
        .center()
        .radius(10.0)
        .motion(rune::tok::motion::SNAPPY)
        .fill(fill)
        .border(
            1.0,
            color(BORDER).alpha(if enabled && !main { 0.18 } else { 0.0 }),
        )
        .child(
            text(title)
                .font(TextStyle::new(13.0, 560.0))
                .color(color(ink)),
        );
    if enabled {
        button
            .hover_fill(if main {
                color(accent).mix(color(0xffffff), 0.24)
            } else {
                color(0x33394f)
            })
            .focusable(true)
            .on_press_tx(press)
    } else {
        button
    }
}

pub fn nav(title: &str, key: &str, selected: bool, accent: u32, view: View) -> El {
    let mut control = row()
        .key(key)
        .role("button")
        .label(title)
        .focus_selected(selected)
        .focusable(true)
        .h(38.0)
        .px(12.0)
        .items_center()
        .justify_start()
        .gap(9.0)
        .radius(10.0)
        .motion(rune::tok::motion::SNAPPY)
        .fill(color(accent).alpha(if selected { 0.14 } else { 0.0 }))
        .hover_fill(color(accent).alpha(if selected { 0.20 } else { 0.08 }));
    if let Some(icon) = match key {
        "platform-facebook" => Some("f"),
        "platform-instagram" => Some("◎"),
        _ => None,
    } {
        control = control.child(
            el().size(22.0, 22.0)
                .radius(7.0)
                .center()
                .fill(color(accent).alpha(0.10))
                .child(line(icon, 14.0, accent)),
        );
    }
    control
        .child(
            text(title)
                .font(TextStyle::new(14.0, 520.0))
                .color(color(if selected { accent } else { MUTED })),
        )
        .on_press_tx(move |s: &mut State, tx| s.switch(view, tx))
}

pub fn secondary(
    key: &str,
    title: &str,
    enabled: bool,
    press: impl Fn(&mut State, &mut Tx) + 'static,
) -> El {
    action(key, title, BORDER, enabled, press)
}

pub fn field(
    state: &State,
    key: &str,
    title: &str,
    initial: &str,
    rows: usize,
    secure: bool,
) -> El {
    let fallback = if secure {
        TextEdit::new(initial).secure()
    } else {
        TextEdit::new(initial)
    };
    let edit = state.values.get(key).unwrap_or(&fallback);
    let name = key.to_owned();
    let input = text_input(edit, TextStyle::new(14.0, 400.0))
        .key(key)
        .label(title)
        .color(color(INK))
        .w_full()
        .min_h(38.0 + 20.0 * (rows.saturating_sub(1)) as f32)
        .padding(10.0)
        .radius(10.0)
        .fill(color(0x0c101a))
        .border(1.0, color(BORDER).alpha(0.22))
        .on_edit(move |s: &mut State| {
            s.values
                .entry(name.clone())
                .or_insert_with(|| fallback.clone())
        });
    let input = if rows == 1 {
        input.single_line()
    } else {
        let name = key.to_owned();
        input.on_submit(move |s: &mut State, _| {
            if let Some(field) = s.values.get_mut(&name) {
                field.insert("\n");
            }
        })
    };
    col()
        .w_full()
        .gap(4.0)
        .child(line(title, 13.0, MUTED))
        .child(input)
}

pub fn choice(
    state: &State,
    key: &str,
    title: &str,
    default: &str,
    options: impl IntoIterator<Item = (String, String)>,
) -> El {
    let options: Vec<_> = options.into_iter().collect();
    let current = state.value(key, default);
    let selected = options
        .iter()
        .find(|(id, _)| id == current)
        .map_or(current, |(_, title)| title);
    let menu_key = key.to_string();
    let mut view = col()
        .w_full()
        .gap(5.0)
        .child(line(title, 13.0, MUTED))
        .child(secondary(
            &format!("choice-{key}"),
            &format!("{selected}  ▾"),
            true,
            move |s, _| {
                s.form_menu = if s.form_menu.as_deref() == Some(&menu_key) {
                    None
                } else {
                    Some(menu_key.clone())
                };
            },
        ));
    if state.form_menu.as_deref() == Some(key) {
        let select_key = key.to_string();
        view = view.child(glass(col().w_full().gap(4.0).padding(6.0), 8.0).children(
            options.into_iter().enumerate().map(|(index, (id, title))| {
                let select_key = select_key.clone();
                secondary(
                    &format!("choose-{select_key}-{index}"),
                    &title,
                    true,
                    move |s, _| {
                        s.set(&select_key, &id);
                        s.form_menu = None;
                    },
                )
            }),
        ));
    }
    view
}

pub fn options<'a>(values: &'a [&'a str]) -> impl Iterator<Item = (String, String)> + 'a {
    values
        .iter()
        .map(|value| (value.to_string(), value.to_string()))
}

pub fn external(key: &str, caption: &str, url: String) -> El {
    secondary(key, caption, !url.is_empty(), move |s, tx| {
        if tx.open_url(&url).is_err() {
            s.notice = "Could not open the link.".into();
            s.error = true;
        }
    })
}

pub fn str_value(value: &Value) -> &str {
    value.as_str().unwrap_or_default()
}
pub fn flag(value: &Value) -> bool {
    value.as_bool().unwrap_or(false)
}
pub fn number(value: &Value) -> u64 {
    value.as_u64().unwrap_or(0)
}
pub fn items(value: &Value) -> &[Value] {
    value.as_array().map_or(&[], Vec::as_slice)
}
