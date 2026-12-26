<p align="center">
  <img src="assets/logo.svg" alt="VaultState logo: a state machine between JSON braces" width="160">
</p>

# VaultState

[![CI](https://github.com/vaultecki/py-vault-automa/actions/workflows/ci.yml/badge.svg)](https://github.com/vaultecki/py-vault-automa/actions/workflows/ci.yml)

A small finite state machine (FSM) for Python. You describe states, transitions
and data in a JSON file; VaultState validates the file, processes events and
notifies listeners through [`psygnal`](https://github.com/pyapp-kit/psygnal) signals.

Despite its name, VaultState has nothing to do with security or secret storage.
Read [Limitations and risks](#limitations-and-risks) before relying on it.

## Installation

Requires Python 3.12 or newer. Install from a checkout of this repository:

```bash
pip install .
```

For development (adds `pytest`, `ruff`, `mypy`):

```bash
pip install -e ".[dev]"
```

The only runtime dependency is `psygnal>=0.11`.

## Quick Start

### 1. Create an FSM configuration

Example (`example_fsm.json`):

```json
{
  "version": 0.1,
  "initial": "Superstate",
  "data": {
    "origin": "38.5200248466315,-28.6320306729769",
    "number_vehicles": 2,
    "role_vehicle1": "lsv",
    "role_vehicle2": "ssv"
  },
  "state": {
    "Superstate": {
      "transition": {
        "init_ok": "mp_init_01"
      }
    },
    "mp_init_01": {
      "transition": {
        "start": "mp_change_02",
        "abort": "mp_end_03"
      },
      "data": {
        "service": "standard"
      }
    },
    "mp_change_02": {
      "data": {
        "rel_pos_vehicle_1": [0.0, 0.0, 10.0],
        "rel_pos_vehicle_2": [-7.0, -7.0, 0.0]
      },
      "transition": {
        "formation_ok": "mp_end_03",
        "abort": "mp_end_03"
      }
    },
    "mp_end_03": {
      "data": {},
      "transition": {}
    }
  }
}
```

### 2. Use the FSM

```python
from vault_state import VaultState
import logging

logging.basicConfig(level=logging.INFO)

fsm = VaultState("example_fsm.json")

print(fsm.get_current_state())        # "Superstate"
print(fsm.get_data())                 # current state data merged with global data
print(fsm.get_possible_transitions()) # ["init_ok"]

fsm.event("init_ok")
print(fsm.get_current_state())        # "mp_init_01"
```

## Limitations and risks

### Not suitable for

- **Safety-critical control.** The bundled example describes vehicle formations,
  but only as sample data. VaultState has no timing guarantees, watchdog,
  redundancy or certification. Do not make it the only safeguard for vehicles,
  machines or people.
- **Access control or secrets.** Anyone who can call `event()` can trigger any
  transition available in the current state. Configuration data is plain text.

### Runtime behaviour

- **Not thread-safe.** There are no locks. Concurrent calls to `event()` or
  `reset()` can lose or misorder transitions. Use one thread, or lock around
  every call.
- **Callbacks run synchronously.** A slow callback blocks `event()`; there is no
  `asyncio` support.
- **No rollback.** The state changes *before* listeners are called. If a callback
  raises, `event()` raises `psygnal.EmitLoopError`, remaining listeners may not
  be notified, and the FSM stays in the new state.
- **Callbacks can lag behind.** If a callback triggers another transition,
  notifications are queued and delivered in order. `get_current_state()` may then
  already be ahead of the state passed to the callback. Callbacks that keep
  triggering each other end in a `RecursionError`.
- **Unknown events do not raise.** They are logged as a warning and `event()`
  returns `False`. `automa_event.emit()` gives no return value, so use `event()`
  if you need to know the outcome.
- **Self-transitions do nothing.** A transition to the same state returns `False`,
  emits no signal and adds no history entry.
- **History grows without limit.** Every state change is kept in memory until
  `reset()`. Call it periodically in long-running processes, or expect memory
  use to rise.
- **No persistence.** State and history are lost when the process ends, and
  changes to the JSON file are not picked up by a running FSM.

### Configuration

- **Only the structure is checked.** Unknown keys are ignored, so a typo such as
  `"transitions"` instead of `"transition"` silently yields a state with no way
  out. Unreachable states and dead ends are not reported.
- **Duplicate JSON keys are not detected.** The last one wins, so a state defined
  twice silently loses its first definition.
- **`version` is not evaluated**, and the contents of `data` are not validated.
- **Load only files you trust.** Loading does not execute code, but there is no
  size limit, and a file controls the state flow and all data your application
  reads from it.
- **Configuration may end up in logs.** State names, event names and the file path
  are logged; values from `data` are not.

### Model

This is a flat FSM: no hierarchical or parallel states, guards, timeouts, or
entry/exit actions. A state named `Superstate`, as in the example, has no special
meaning.

## Logging

VaultState uses Python's standard `logging` module.

```python
import logging

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger('VaultState')
logger.setLevel(logging.INFO)
```

Levels used:

- **DEBUG**: queries, data access, transitions found while loading
- **INFO**: initialization, state changes, reset
- **WARNING**: events with no matching transition, ignored transitions (non-strict mode)
- **ERROR**: validation errors, file errors

## API Reference

### Constructor

```python
VaultState(filename: str | os.PathLike[str], strict_mode: bool = True)
```

- `filename`: path to the JSON configuration file
- `strict_mode`: decides what happens if a transition points to an undefined state.
  `True` raises `FSMValidationError`; `False` logs a warning and ignores that
  transition. All other validation errors raise in both modes.

Raises `FSMValidationError` on invalid configuration, `FileNotFoundError` if the file doesn't exist.

### State queries

```python
get_current_state() -> str
get_all_states() -> list[str]
get_state_history() -> list[str]
```

### Data access

```python
get_data() -> dict[str, Any]
```
Data for the current state, merged with global data. On equal keys the state wins;
nested values are replaced, not merged. Returns a copy.

```python
get_data_state(state: str | None = None) -> dict[str, Any]
```
Data for a specific state, or global data if `state=None`. Returns a
copy; an unknown state yields an empty dictionary.

### Transitions

```python
event(event: str | None = None) -> bool
```
Processes an event and transitions if valid. Returns `True` if the state changed.

```python
get_possible_transitions() -> list[str]
is_valid_transition(event: str) -> bool
```

### Utility

```python
reset() -> None
```
Resets to the initial state and clears history. Always emits `automa_state_changed`.

```python
export_graph() -> dict[str, Any]
```
Returns:
```python
{
    "nodes": ["State1", "State2", ...],
    "edges": [{"from": "State1", "to": "State2", "label": "event1"}, ...],
    "initial": "State1"
}
```

### Signals

Two `psygnal` signals. They are declared on the class, but each instance has its own:

```python
VaultState.automa_event          # trigger an event
VaultState.automa_state_changed  # fired on state change
```

```python
fsm.automa_state_changed.connect(lambda new_state: print(f"New state: {new_state}"))
fsm.automa_event.emit("init_ok")
```

> psygnal holds bound methods only weakly. If you connect `listener.on_change`,
> keep a reference to `listener`; once it is garbage-collected, the callback
> silently stops firing. Functions and lambdas are kept alive by the signal.

## JSON Schema

```json
{
  "version": <float>,
  "initial": <string>,
  "data": {
    "<key>": <value>
  },
  "state": {
    "<state_name>": {
      "data": {
        "<key>": <value>
      },
      "transition": {
        "<event_name>": "<target_state>"
      }
    }
  }
}
```

`initial` and `state` are required; `version` and `data` are optional.

Validation rules:

- `state` must be present
- `initial` must be present and defined in `state`
- `state`, each state, and every `transition` and `data` must be dictionaries
- transition targets must be strings
- all transition targets must exist in `state` (see `strict_mode`)

## Error Handling

```python
from vault_state import VaultState, FSMValidationError

try:
    fsm = VaultState("my_fsm.json")
except FileNotFoundError as e:
    ...
except FSMValidationError as e:
    ...
```

## Testing

```bash
pip install -e ".[dev]"
pytest
```

Tests live in `tests/test_vault_state.py` and cover validation (missing/invalid
fields, strict vs. non-strict mode), transitions, state history, data merging,
signals, and `export_graph()`.

Running the module directly walks through the example FSM:

```bash
python vault_state.py
```

## Linting and Type Checking

```bash
ruff check .
mypy
```

Both are configured in `pyproject.toml` and run in CI (`.github/workflows/ci.yml`)
across Python 3.12–3.14, along with `pytest`.

## License

Copyright 2025 ecki. Licensed under [Apache-2.0](LICENSE).
