"""equerry: the organisation layer's desk contract for a fleet of coding agents.

The contract is one JSON Schema file (``equerry/schemas/equerry.schema.json``); this
package ships it, validates against it, and carries the Python types generated from it.

>>> from equerry import validate, kinds
>>> 'VerbInvocation' in kinds()
True

See ``docs/item.md`` for the prose contract and ``docs/adr/0001-*`` for its decisions.
"""

from equerry.contract import errors, is_valid, kinds, schema, validate, validator

__all__ = ["errors", "is_valid", "kinds", "schema", "validate", "validator"]
