# Copyright [2025] [ecki]
# SPDX-License-Identifier: Apache-2.0

"""JSON-based finite state machine with validation and signals."""
from __future__ import annotations

import copy
import json
import logging
import os
from pathlib import Path
from typing import Any, NoReturn

from psygnal import Signal

# Configure module logger
logger = logging.getLogger('VaultState')


class FSMValidationError(Exception):
    """Custom exception for FSM validation errors."""


def _fail(message: str) -> NoReturn:
    """Log a validation error and raise it."""
    logger.error(message)
    raise FSMValidationError(message)


class VaultState:
    """
    Finite State Machine implementation based on JSON configuration.

    Supports state transitions via events and provides signals for state changes.
    """

    automa_event = Signal(str)
    # "queued": if a callback triggers another transition, every listener still
    # sees the state changes in the order in which they happened.
    automa_state_changed = Signal(str, reemission="queued")

    def __init__(self, filename: str | os.PathLike[str], strict_mode: bool = True):
        """
        Initialize the FSM from a JSON file.

        Args:
            filename: Path to the FSM JSON configuration file
            strict_mode: If True, a transition to an undefined state raises. If False,
                such a transition is logged and ignored. All other validation errors
                raise in both modes.

        Raises:
            FSMValidationError: If the FSM configuration is invalid
            FileNotFoundError: If the configuration file doesn't exist
        """
        self.__filename = Path(filename)
        self.__strict_mode = strict_mode
        self.__transition_dict: dict[tuple[str, str], str] = {}
        self.__current_state: str = ""
        self.__data: dict[str, Any] = {}
        self.__state_history: list[str] = []

        logger.info(f"Initializing FSM from {self.__filename}")

        self.__read_fsm_file()
        self.__validate_and_analyse_data()
        self.automa_event.connect(self.event)

        logger.info(f"FSM initialized successfully with initial state: {self.__current_state}")

    def __read_fsm_file(self) -> None:
        """
        Reads JSON from file and saves data as dict.

        Raises:
            FileNotFoundError: If file doesn't exist
            FSMValidationError: If JSON is invalid
        """
        if not self.__filename.exists():
            error_msg = f"FSM file not found: {self.__filename}"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        try:
            with open(self.__filename, encoding='utf-8') as file:
                self.__data = json.load(file)
            logger.debug(f"Successfully loaded JSON from {self.__filename}")
        except (ValueError, RecursionError) as e:
            # ValueError covers JSONDecodeError and UnicodeDecodeError
            error_msg = f"Invalid JSON in {self.__filename}: {e}"
            logger.error(error_msg)
            raise FSMValidationError(error_msg) from e
        except OSError as e:
            error_msg = f"Error reading file {self.__filename}: {e}"
            logger.error(error_msg)
            raise FSMValidationError(error_msg) from e

    def __validate_and_analyse_data(self) -> None:
        """
        Validates FSM structure and builds transition dictionary.

        Raises:
            FSMValidationError: If FSM structure is invalid
        """
        logger.debug("Starting FSM validation")

        if not isinstance(self.__data, dict):
            _fail("FSM configuration must be a JSON object (dictionary)")

        for field in ("state", "initial"):
            if field not in self.__data:
                _fail(f"Missing '{field}' field in FSM configuration")

        initial_state = self.__data["initial"]
        states = self.__data["state"]

        if not isinstance(states, dict):
            _fail("Field 'state' must be a dictionary")
        if not isinstance(initial_state, str):
            _fail("Field 'initial' must be a string")
        if initial_state not in states:
            _fail(f"Initial state '{initial_state}' not found in state definitions")
        if not isinstance(self.__data.get("data", {}), dict):
            _fail("Global 'data' must be a dictionary")

        # Build transition dictionary
        for state, value in states.items():
            if not isinstance(value, dict):
                _fail(f"State '{state}' must be a dictionary")
            if not isinstance(value.get("data", {}), dict):
                _fail(f"Data for state '{state}' must be a dictionary")

            transitions = value.get("transition", {})
            if not isinstance(transitions, dict):
                _fail(f"Transitions for state '{state}' must be a dictionary")

            for event, target_state in transitions.items():
                if not isinstance(target_state, str):
                    _fail(f"Target for event '{event}' in state '{state}' must be a string")

                if target_state not in states:
                    msg = (
                        f"Target state '{target_state}' for event '{event}' "
                        f"in state '{state}' doesn't exist"
                    )
                    if self.__strict_mode:
                        _fail(msg)
                    logger.warning(f"{msg}; transition ignored")
                    continue

                self.__transition_dict[(state, event)] = target_state
                logger.debug(f"Added transition: {state} --[{event}]--> {target_state}")

        self.__current_state = initial_state
        self.__state_history.append(initial_state)

        logger.info(
            f"Validation complete: {len(states)} states, {len(self.__transition_dict)} transitions"
        )

    def get_current_state(self) -> str:
        """Returns the current state name."""
        logger.debug(f"Current state queried: {self.__current_state}")
        return self.__current_state

    def get_state_history(self) -> list[str]:
        """Returns the history of state transitions."""
        logger.debug(f"State history queried: {len(self.__state_history)} states")
        return self.__state_history.copy()

    def get_data(self) -> dict[str, Any]:
        """Returns a copy of the current state's data merged with global data."""
        global_data = self.get_data_state()
        state_data = self.get_data_state(self.__current_state)

        # Merge global and state-specific data (state data takes precedence)
        merged_data = {**global_data, **state_data}
        logger.debug(f"Data for state '{self.__current_state}': {len(merged_data)} keys")
        return merged_data

    def get_data_state(self, state: str | None = None) -> dict[str, Any]:
        """
        Returns a copy of the data for a specific state, or of the global data.

        Args:
            state: State name, or None for global data

        Returns:
            Dictionary with state-specific or global data
        """
        if state is None:
            data = self.__data.get("data", {})
            logger.debug(f"Global data queried: {len(data)} keys")
            return copy.deepcopy(data)

        data = self.__data.get("state", {}).get(state, {}).get("data", {})
        logger.debug(f"Data for state '{state}': {len(data)} keys")
        return copy.deepcopy(data)

    def event(self, event: str | None = None) -> bool:
        """
        Process an event and transition to new state if possible.

        Args:
            event: Event name to process

        Returns:
            True if state changed, False otherwise (including self-transitions)
        """
        if event is None:
            logger.warning("event() called with None")
            return False

        old_state = self.__current_state
        new_state = self.__transition_dict.get(
            (self.__current_state, event),
            self.__current_state
        )

        # Use equality comparison, not identity
        if old_state != new_state:
            self.__current_state = new_state
            self.__state_history.append(new_state)
            logger.info(f"Event '{event}' triggered: {old_state} -> {new_state}")
            self.automa_state_changed.emit(self.__current_state)
            return True
        else:
            # Log invalid transition attempt
            if (old_state, event) not in self.__transition_dict:
                logger.warning(f"No transition for event '{event}' in state '{old_state}'")
            else:
                logger.debug(f"Event '{event}' triggered but state unchanged: {old_state}")
            return False

    def get_possible_transitions(self) -> list[str]:
        """
        Returns list of valid events for the current state.

        Returns:
            List of event names that can be triggered from current state
        """
        transitions = [
            event for state, event in self.__transition_dict
            if state == self.__current_state
        ]
        logger.debug(f"Possible transitions from '{self.__current_state}': {transitions}")
        return transitions

    def is_valid_transition(self, event: str) -> bool:
        """
        Check if an event is valid for the current state.

        Args:
            event: Event name to check

        Returns:
            True if transition exists, False otherwise
        """
        is_valid = (self.__current_state, event) in self.__transition_dict
        logger.debug(f"Transition validation for '{event}' in '{self.__current_state}': {is_valid}")
        return is_valid

    def reset(self) -> None:
        """Reset FSM to initial state and clear history."""
        initial_state = self.__data.get("initial", "")
        logger.info(f"Resetting FSM to initial state: {initial_state}")
        self.__current_state = initial_state
        self.__state_history = [self.__current_state]
        self.automa_state_changed.emit(self.__current_state)

    def get_all_states(self) -> list[str]:
        """Returns list of all defined states."""
        states = list(self.__data.get("state", {}).keys())
        logger.debug(f"All states queried: {len(states)} states")
        return states

    def export_graph(self) -> dict[str, Any]:
        """
        Export FSM structure for visualization.

        Returns:
            Dictionary with nodes and edges for graph visualization
        """
        nodes = self.get_all_states()
        edges = [
            {"from": state, "to": target, "label": event}
            for (state, event), target in self.__transition_dict.items()
        ]

        graph = {
            "nodes": nodes,
            "edges": edges,
            "initial": self.__data.get("initial", "")
        }

        logger.debug(f"Graph exported: {len(nodes)} nodes, {len(edges)} edges")
        return graph


def _print_state_changed(new_state: str) -> None:
    """Callback for state change signal."""
    print(f"✓ State changed to: {new_state}")


if __name__ == '__main__':
    # Configure logging for testing
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Walk through the example FSM
    print("=== VaultState FSM demo ===\n")

    json_file = Path(__file__).parent / "example_fsm.json"

    try:
        fsm = VaultState(json_file)
        fsm.automa_state_changed.connect(_print_state_changed)

        print(f"\nInitial state: {fsm.get_current_state()}")
        print(f"Global + state data: {fsm.get_data()}")
        print(f"Possible transitions: {fsm.get_possible_transitions()}\n")

        # Test valid transition
        print("→ Emitting 'init_ok' event:")
        fsm.automa_event.emit("init_ok")
        print(f"Current state: {fsm.get_current_state()}")
        print(f"State data: {fsm.get_data()}")
        print(f"Possible transitions: {fsm.get_possible_transitions()}\n")

        # Test another transition
        print("→ Emitting 'start' event:")
        fsm.event("start")
        print(f"Current state: {fsm.get_current_state()}")
        print(f"State data: {fsm.get_data()}")
        print(f"Possible transitions: {fsm.get_possible_transitions()}\n")

        # Test invalid transition
        print("→ Attempting invalid 'invalid_event':")
        fsm.event("invalid_event")
        print()

        # Show history
        print(f"State history: {' → '.join(fsm.get_state_history())}")

        # Export graph
        print(f"\nGraph structure: {json.dumps(fsm.export_graph(), indent=2)}")

    except (FSMValidationError, FileNotFoundError) as e:
        logger.error(f"Failed to initialize FSM: {e}")
        print(f"Error: {e}")
