// SPDX-FileCopyrightText: Copyright (c) 2023-2026 Yegor Bugayenko
// SPDX-License-Identifier: MIT

use micromap::Map;
use std::hint::black_box;

#[test]
fn probe_starts_empty_and_inserts_fresh_keys_in_both_variants() {
    const CAP: usize = 64;
    for _ in 0..3 {
        let mut map = Map::<usize, u64, CAP>::new();
        assert_eq!(map.len(), 0, "The routine must start with an empty map");
        for i in 0..CAP {
            assert!(
                black_box(map.insert(i, 256)).is_none(),
                "Every iteration must insert new keys"
            );
        }
        assert_eq!(map.len(), CAP, "The iteration must insert 64 new keys");
    }
    for _ in 0..3 {
        let mut map = Map::<usize, u64, CAP>::new();
        assert_eq!(map.len(), 0, "The routine must start with an empty map");
        for i in 0..CAP {
            assert!(
                map.insert(i, 256).is_none(),
                "Every iteration must insert new keys"
            );
        }
        assert_eq!(map.len(), CAP, "The iteration must insert 64 new keys");
        black_box(&map);
    }
}
