//! Spotify: links, reading playlists, matching songs on YouTube Music, the signed-in account.

use once_cell::sync::Lazy;
use regex::Regex;

/// ("playlist" | "album" | "track", id) from an open.spotify.com link or spotify: URI.
pub fn spotify_link(text: &str) -> Option<(String, String)> {
    static RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?|spotify:)(playlist|album|track)[/:]([A-Za-z0-9]{10,})").unwrap());
    let c = RE.captures(text)?;
    Some((c[1].to_string(), c[2].to_string()))
}
