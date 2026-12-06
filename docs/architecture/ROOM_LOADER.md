# Rooms and book-wide state

The current implementation is `runtime/kit_rooms.py`, with book-wide Map projection in `runtime/kit_module_map.py` and preparation in `runtime/kit_map_prep.py`. Rooms are loaded from the supplied adventure and its validated Map or an explicitly selected authored room. There is no default adventure fixture. State continuity and player ZIP resume are separate contracts. See `docs/rebuild/MODULE_MAP.md`, `docs/HOST_GUIDE.md` and `PROJECT_CONTROL.md` for the current contracts and remaining defects.
