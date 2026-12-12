// SPDX-FileCopyrightText: Copyright (c) 2023-2026 Yegor Bugayenko
// SPDX-License-Identifier: MIT

use super::iterators::slice_iter;
use super::Map;
use core::{fmt, iter::FusedIterator, mem::MaybeUninit};

impl<K, V, const N: usize> Map<K, V, N> {
    /// Clears the map, returning all key-value pairs as an iterator. For reuse, the
    /// memory of capacity `N` will be kept.
    ///
    /// If the returned iterator is dropped before being fully consumed, it drops the
    /// remaining key-value pairs. The returned iterator keeps a mutable borrow on
    /// the map to optimize its implementation.
    ///
    /// # Examples
    /// ```
    /// use micromap::Map;
    /// let mut a = Map::<_, _, 3>::new();
    /// a.insert(1, "a");
    /// a.insert(2, "b");
    /// for (k, v) in a.drain().take(1) {
    ///     assert!(k == 1 || k == 2);
    ///     assert!(v == "a" || v == "b");
    /// }
    /// assert!(a.is_empty());
    /// ```
    pub fn drain(&mut self) -> Drain<'_, K, V> {
        let drain = Drain {
            iter: self.pairs[0..self.len].iter_mut(),
        };
        self.len = 0;
        drain
    }
}

/// A draining iterator over the entries of a `Map`.
///
/// This `struct` is created by the [`drain`][`Map::drain`] method on [`Map`].
/// See its documentation for more.
///
/// # Example
/// ```
/// use micromap::Map;
/// let mut map = Map::from([("a", 1), ("b", 2)]);
/// assert_eq!(map.len(), 2);
/// let iter = map.drain();
/// assert_eq!(iter.len(), 2);
/// // assert_eq!(map.len(), 0); // Drain keeps a mutable borrow on the map
/// drop(iter);
/// assert_eq!(map.len(), 0); // Now we can use the map's borrow
/// ```
#[must_use = "iterators are lazy and do nothing unless consumed"]
pub struct Drain<'a, K, V> {
    iter: core::slice::IterMut<'a, MaybeUninit<(K, V)>>,
}

impl<K, V> fmt::Debug for Drain<'_, K, V>
where
    K: fmt::Debug,
    V: fmt::Debug,
{
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_list()
            .entries(slice_iter(self.iter.as_slice()))
            .finish()
    }
}

impl<K, V> Drop for Drain<'_, K, V> {
    fn drop(&mut self) {
        let remaining = core::mem::take(&mut self.iter).into_slice();
        let pairs = core::ptr::slice_from_raw_parts_mut(
            remaining.as_mut_ptr().cast::<(K, V)>(),
            remaining.len(),
        );
        // SAFETY: `remaining` is exactly the part of the map's array that was
        // not yielded by `next()` yet, so every slot in it holds an initialized
        // `(K, V)`; the taken iterator is empty, thus nothing can read them
        // again. Unlike dropping the slots one by one in a loop, slice drop
        // glue keeps destroying the tail if one destructor panics.
        unsafe { core::ptr::drop_in_place(pairs) };
    }
}

impl<K, V> Iterator for Drain<'_, K, V> {
    type Item = (K, V);

    #[inline]
    fn next(&mut self) -> Option<(K, V)> {
        self.iter.next().map(|p| unsafe { p.assume_init_read() })
    }

    #[inline]
    fn size_hint(&self) -> (usize, Option<usize>) {
        (self.iter.len(), Some(self.iter.len()))
    }
}

impl<K, V> ExactSizeIterator for Drain<'_, K, V> {
    #[inline]
    fn len(&self) -> usize {
        self.iter.len()
    }
}

impl<K, V> FusedIterator for Drain<'_, K, V> {}

#[cfg(test)]
mod tests {
    use super::Map;

    #[test]
    fn normal_drain() {
        let mut map = Map::<char, u8, 10>::from_iter([('a', 97), ('b', 98), ('c', 99), ('d', 100)]);
        let mut cloned_map = map.clone();
        let mut drain = map.drain();
        // For ExactSizeIterator
        assert_eq!(drain.len(), drain.size_hint().0);
        // Consume the first two items by iterator
        assert_eq!(drain.next(), Some(('a', 97)));
        assert_eq!(drain.next(), Some(('b', 98)));
        // We can fuse the drain
        let mut fuse_it = drain.fuse();
        assert_eq!(fuse_it.next(), Some(('c', 99)));
        assert_eq!(fuse_it.next(), Some(('d', 100)));
        // Further calls to next() should return None
        assert!(fuse_it.next().is_none());
        // Then fuse works. (It doesn't make sense in our Drain really, but it can.)
        assert!(fuse_it.next().is_none());
        let mut drain = cloned_map.drain();
        assert_eq!(drain.next(), Some(('a', 97)));
        // Three elements left for Drop
        drop(drain);
    }

    #[test]
    fn drops_all_pairs_when_one_panics() {
        use std::cell::Cell;
        use std::panic::{catch_unwind, AssertUnwindSafe};
        use std::rc::Rc;
        struct Probe(bool, Rc<Cell<usize>>);
        impl Drop for Probe {
            fn drop(&mut self) {
                self.1.set(self.1.get() + 1);
                if self.0 {
                    panic!("the first drained value panics");
                }
            }
        }
        let drops = Rc::new(Cell::new(0));
        let mut map: Map<u8, Probe, 2> = Map::new();
        map.insert(0, Probe(true, Rc::clone(&drops)));
        map.insert(1, Probe(false, Rc::clone(&drops)));
        let drained = catch_unwind(AssertUnwindSafe(|| drop(map.drain())));
        assert!(drained.is_err());
        assert!(map.is_empty());
        drop(map);
        assert_eq!(drops.get(), 2);
    }

    #[test]
    fn drops_remaining_pairs_after_partial_drain() {
        use std::cell::Cell;
        use std::panic::{catch_unwind, AssertUnwindSafe};
        use std::rc::Rc;
        struct Probe(bool, Rc<Cell<usize>>);
        impl Drop for Probe {
            fn drop(&mut self) {
                self.1.set(self.1.get() + 1);
                if self.0 {
                    panic!("the first remaining value panics");
                }
            }
        }
        let drops = Rc::new(Cell::new(0));
        let mut map: Map<u8, Probe, 3> = Map::new();
        map.insert(0, Probe(false, Rc::clone(&drops)));
        map.insert(1, Probe(true, Rc::clone(&drops)));
        map.insert(2, Probe(false, Rc::clone(&drops)));
        let mut drain = map.drain();
        let held = drain.next().expect("the first pair");
        assert_eq!(drops.get(), 0);
        let drained = catch_unwind(AssertUnwindSafe(|| drop(drain)));
        assert!(drained.is_err());
        // Both pairs left in the iterator are destroyed, even though the first
        // of them panics while being dropped.
        assert_eq!(drops.get(), 2);
        // The pair yielded by next() is still alive, and it is dropped here,
        // exactly once, by the caller.
        drop(held);
        assert_eq!(drops.get(), 3);
    }

    #[test]
    fn debug_trait_for_drain() {
        let mut map = Map::from([('x', 120), ('y', 121), ('z', 122)]);
        let drain = map.drain();
        // use Debug trait by `format!` macro
        let debug_output = format!("{:?}", drain);
        assert!(debug_output.contains("('x', 120)"));
        assert!(debug_output.contains("('y', 121)"));
        assert!(debug_output.contains("('z', 122)"));
    }
}
