//! Features still being ported; each moves to its own module.
use super::App;
use egui::Ui;

impl App {
    pub(super) fn spotify_desc(&self) -> String { String::new() }
    pub(super) fn spotify_signed_in(&self) -> bool { false }
    pub(super) fn spotify_signout(&mut self) {}
    pub(super) fn spotify_signin(&mut self) {}
    pub(super) fn import_my_spotify(&mut self) {}
    pub(super) fn import_spotify_prompt(&mut self) {}
    pub(super) fn import_spotify(&mut self, _link: &str) {}
    pub(super) fn download_collection(&mut self, _it: &crate::ytm::Item) {}
    pub(super) fn sync_spotify(&mut self, _manual: bool) {}
    pub(super) fn spotify_links_ui(&mut self, _ui: &mut Ui) {}
    pub(super) fn together_label(&self) -> String { "Together".into() }
    pub(super) fn lt_follower(&self) -> bool { false }
    pub(super) fn together_on(&self) -> bool { false }
    pub(super) fn together_menu(&mut self) {}
    pub(super) fn rpc_setup(&mut self) {}
    pub(super) fn update_text(&self) -> String { String::new() }
    pub(super) fn apply_update(&mut self) {}
    pub(super) fn check_update(&mut self, _manual: bool) {}
}
