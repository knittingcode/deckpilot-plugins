//! The four presets and how a terminal run's status maps to them.
//!
//! The defaults are DeckPilot's built-in terminal status
//! (`builtin:terminal-status`, `docs/key-effects.md`): a yellow pulse while
//! running (18 % to 100 %, every 1.4 s, 4 units thick, radius 8), five
//! quick green or red flashes (120 ms on, 120 ms off, 6 units thick) when
//! it succeeded or failed, and two grey ones when it was cancelled. The
//! colours and counts are the plugin's settings.

use serde_json::{Value, json};

/// What a key shows.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Preset {
    Running,
    Succeeded,
    Failed,
    Cancelled,
}

impl Preset {
    pub const ALL: [Self; 4] = [
        Self::Running,
        Self::Succeeded,
        Self::Failed,
        Self::Cancelled,
    ];

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Running => "running",
            Self::Succeeded => "succeeded",
            Self::Failed => "failed",
            Self::Cancelled => "cancelled",
        }
    }

    pub fn parse(text: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|p| p.as_str() == text)
    }

    /// The preset for a Run in terminal node's `status` output (DeckPilot
    /// `TerminalStatus`): started is running; succeeded and cancelled are
    /// themselves; a failure, a signal, a launch failure and a lost session
    /// are failures. `None` for anything else.
    pub fn of_status(status: &str) -> Option<Self> {
        match status.trim() {
            "started" => Some(Self::Running),
            "succeeded" => Some(Self::Succeeded),
            "cancelled" => Some(Self::Cancelled),
            "failed" | "signaled" | "launchFailed" | "lost" => Some(Self::Failed),
            _ => None,
        }
    }
}

/// The settings' colours and counts, DeckPilot's defaults where unset.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Look {
    pub running: String,
    pub succeeded: String,
    pub failed: String,
    pub cancelled: String,
    pub flashes: u8,
    pub cancelled_flashes: u8,
}

pub const RUNNING_YELLOW: &str = "#facc15";
pub const SUCCESS_GREEN: &str = "#22c55e";
pub const FAILURE_RED: &str = "#dc2626";
pub const CANCELLED_GREY: &str = "#9ca3af";

impl Default for Look {
    fn default() -> Self {
        Self {
            running: RUNNING_YELLOW.into(),
            succeeded: SUCCESS_GREEN.into(),
            failed: FAILURE_RED.into(),
            cancelled: CANCELLED_GREY.into(),
            flashes: 5,
            cancelled_flashes: 2,
        }
    }
}

/// Whether `text` is a colour `#rrggbb`.
pub fn is_color(text: &str) -> bool {
    text.len() == 7 && text.starts_with('#') && text.bytes().skip(1).all(|b| b.is_ascii_hexdigit())
}

impl Look {
    /// The look from the plugin's settings: a colour that is not
    /// `#rrggbb` and a count outside 1 to 10 keep the default.
    pub fn from_settings(settings: Option<&deckpilot_plugin_sdk::Settings>) -> Self {
        let mut look = Self::default();
        let Some(settings) = settings else {
            return look;
        };
        for (key, slot) in [
            ("runningColor", &mut look.running),
            ("succeededColor", &mut look.succeeded),
            ("failedColor", &mut look.failed),
            ("cancelledColor", &mut look.cancelled),
        ] {
            if let Some(color) = settings.text(key).filter(|c| is_color(c)) {
                color.clone_into(slot);
            }
        }
        for (key, slot) in [
            ("flashCount", &mut look.flashes),
            ("cancelledFlashCount", &mut look.cancelled_flashes),
        ] {
            if let Some(count) = settings
                .integer(key)
                .and_then(|n| u8::try_from(n).ok())
                .filter(|n| (1..=10).contains(n))
            {
                *slot = count;
            }
        }
        look
    }

    pub fn color(&self, preset: Preset) -> &str {
        match preset {
            Preset::Running => &self.running,
            Preset::Succeeded => &self.succeeded,
            Preset::Failed => &self.failed,
            Preset::Cancelled => &self.cancelled,
        }
    }

    /// The effect of `preset`, in DeckPilot's JSON, in `color` (else the
    /// preset's); a running pulse stops after `timeout_ms` if given.
    pub fn effect(&self, preset: Preset, color: Option<&str>, timeout_ms: Option<u32>) -> Value {
        let color = color.unwrap_or_else(|| self.color(preset));
        match preset {
            Preset::Running => {
                let mut pulse = json!({
                    "type": "pulse", "color": color, "minOpacity": 18, "maxOpacity": 100,
                    "cycleMs": 1400, "thickness": 4, "radius": 8, "easing": "sine",
                });
                if let Some(ms) = timeout_ms {
                    pulse["timeoutMs"] = json!(ms);
                }
                pulse
            }
            Preset::Succeeded | Preset::Failed | Preset::Cancelled => {
                let count = if preset == Preset::Cancelled {
                    self.cancelled_flashes
                } else {
                    self.flashes
                };
                json!({
                    "type": "flash", "color": color, "count": count, "onMs": 120, "offMs": 120,
                    "thickness": 6, "radius": 8,
                })
            }
        }
    }
}
