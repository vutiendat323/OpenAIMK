//! The language of the screen: Vietnamese or English. Kept per thread, because only the thread
//! that draws needs it (and tests that switch it do not disturb each other).

use std::cell::Cell;

thread_local!(static ENGLISH: Cell<bool> = const { Cell::new(false) });

pub fn english() -> bool {
    ENGLISH.with(Cell::get)
}

pub fn set(english: bool) {
    ENGLISH.with(|e| e.set(english));
}

/// `t!(vietnamese, english)`: only the one in use is evaluated.
macro_rules! t {
    ($vi:expr, $en:expr) => {
        if $crate::lang::english() {
            $en
        } else {
            $vi
        }
    };
}
