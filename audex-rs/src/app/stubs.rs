//! Features still being ported; each moves to its own module.
use super::App;
use egui::Ui;

impl App {
    pub(super) fn together_label(&self) -> String { "Together".into() }
    pub(super) fn lt_follower(&self) -> bool { false }
    pub(super) fn together_on(&self) -> bool { false }
    pub(super) fn together_menu(&mut self) {}
}
