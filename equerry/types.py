"""Python types for the desk contract, generated from ``equerry/schemas/equerry.schema.json``.

Do not edit: run ``python scripts/generate_types.py``. ``TypedDict`` because every
consumer holds these as JSON dicts; a key that is a Python keyword (``from``) uses the
functional form so the key keeps its name.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, NotRequired, Optional, TypedDict, Union


class Said(TypedDict):
    at: Optional[str]
    basis: str


class ActionRequest(TypedDict):
    action: str
    args: NotRequired[Dict[str, Any]]


class PredictedObjection(TypedDict):
    risk: Literal['low', 'medium', 'high', 'uncalibrated']
    coverage: Literal['direct', 'adjacent', 'none']
    reason: NotRequired[str]
    instead: NotRequired[str]
    settle: NotRequired[str]
    sources: NotRequired[List[str]]
    by: str
    at: NotRequired[str]


class ReviewItem(TypedDict):
    concern: str
    severity: Literal['blocker', 'major', 'minor', 'note']
    summary: str
    ref: NotRequired[str]
    by: str


class Session(TypedDict):
    id: str
    name: NotRequired[str]
    cwd: NotRequired[str]


class Link(TypedDict):
    label: str
    url: str
    kind: NotRequired[str]


class Attention(TypedDict):
    seen_at: NotRequired[str]
    seen_revision: NotRequired[int]
    shown_count: NotRequired[int]


State = Literal[
    'submitted',
    'working',
    'input-required',
    'completed',
    'failed',
    'canceled',
    'rejected',
]


ResponseType = Literal['accept', 'edit', 'respond', 'ignore', 'later']


Surface = Literal['tap', 'push_action', 'voice', 'terminal', 'gate', 'tick']


ActionClass = Literal[
    'spend',
    'delete',
    'message_person',
    'publish',
    'merge_outside_orgs',
    'secret_or_account_change',
    'create_agent_primitive',
    'grant_permission',
    'schedule',
    'read_sensitive_field',
    'reversible',
    'unknown',
]


class Option(TypedDict):
    id: str
    label: str
    effect: NotRequired[str]
    action_class: NotRequired[ActionClass]
    reversibility: NotRequired[Literal['two_way', 'one_way', 'unknown']]
    action_request: NotRequired[ActionRequest]


class Window(TypedDict):
    start: str
    end: str


class EventTrigger(TypedDict):
    source: str
    match: str


class Fallback(TypedDict):
    after: NotRequired[str]
    to: NotRequired[str]


class Trigger(TypedDict):
    kind: Literal['time', 'window', 'event', 'none']
    at: NotRequired[str]
    window: NotRequired[Window]
    event: NotRequired[EventTrigger]
    tz: NotRequired[str]
    floating: NotRequired[bool]
    rrule: NotRequired[str]
    fallback: NotRequired[Fallback]


class Channel(TypedDict):
    start: NotRequired[Literal['L0', 'L1', 'L2', 'L3', 'L4']]
    max: NotRequired[Literal['L0', 'L1', 'L2', 'L3', 'L4']]
    respect_quiet_hours: NotRequired[bool]


class Reminder(TypedDict):
    intent: str
    verbatim: NotRequired[str]
    trigger: Trigger
    channel: NotRequired[Channel]
    done_when: NotRequired[str]
    echo: NotRequired[str]
    snoozes: NotRequired[int]


class RevisedData(TypedDict):
    revision: int
    patch: List
    reason: NotRequired[str]
    by: str


class AnnotatedData(TypedDict):
    field: Literal[
        'predicted_objection',
        'review',
        'attention',
        'labels',
        'remind_at',
        'expectation',
    ]
    value: Any
    by: str


StateChangedData = TypedDict(
    'StateChangedData',
    {
        'from': Optional[State],
        'to': State,
        'cause': Literal['submit', 'gate', 'verb', 'receipt', 'raiser', 'tick'],
        'by': str,
        'reason': NotRequired[str],
    },
)


class DeliveredData(TypedDict):
    channel: str
    level: NotRequired[Literal['L0', 'L1', 'L2', 'L3', 'L4']]
    brief_id: NotRequired[str]
    revision: int


class RefusedData(TypedDict):
    reason: Literal[
        'stale_revision',
        'not_allowed',
        'not_principal_surface',
        'key_conflict',
        'terminal_state',
        'off_by_consent',
    ]
    verb: NotRequired[str]
    idempotency_key: NotRequired[str]
    by: str
    surface: NotRequired[str]
    detail: NotRequired[str]


class WokeData(TypedDict):
    remind_at: str
    trigger: NotRequired[str]


class SourceCheckedData(TypedDict):
    source: str
    ok: bool
    reason: NotRequired[str]


class RevisedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.revised']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: RevisedData


class AnnotatedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.annotated']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: AnnotatedData


class StateChangedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.state_changed']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: StateChangedData


class DeliveredEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.delivered']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: DeliveredData


class RefusedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.refused']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: RefusedData


class WokeEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.woke']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: WokeData


class SourceCheckedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.source.checked']
    subject: NotRequired[str]
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: SourceCheckedData


class OverriddenData(TypedDict):
    undone: Literal['revert', 'close', 'delete', 'reopen', 'edit', 'other']
    target: str
    item: NotRequired[str]
    by: str
    observed_via: NotRequired[str]
    detail: NotRequired[str]


Confidence = Literal['low', 'moderate', 'high']


class VerbInvocation(TypedDict):
    item: NotRequired[str]
    verb: ResponseType
    revision: int
    args: NotRequired[Dict[str, Any]]
    text: NotRequired[str]
    until: NotRequired[str]
    by: str
    surface: Surface
    at: NotRequired[str]
    idempotency_key: str


class Actor(TypedDict):
    id: str
    kind: Literal[
        'principal',
        'secretary',
        'session',
        'team',
        'representative',
        'reviewer',
        'meta-judge',
        'gate',
        'tick',
        'adapter',
        'observer',
    ]
    name: NotRequired[str]


class Source(TypedDict):
    name: str
    ok: bool
    checked_at: NotRequired[str]
    reason: NotRequired[str]


TeamVerdict = Literal['covered', 'covered-with-gaps', 'train', 'hire', 'escalate']


TeamOutcome = Literal['accepted', 'revised', 'rejected']


GrowthKind = Literal['train', 'hire', 'retire', 'merge', 'quarantine', 'tools']


GrowthStatus = Literal[
    'proposed', 'admitted', 'rejected', 'withdrawn', 'retired', 'quarantined'
]


GrowthClass = Literal['mechanic', 'instance']


class CoverageLine(TypedDict):
    id: str
    when: str
    team: str
    ask: str
    verdict: TeamVerdict


class OutcomeLine1(TypedDict):
    id: str
    when: str
    team: NotRequired[str]
    outcome: TeamOutcome
    quality: NotRequired[List]
    note: NotRequired[str]
    outcome_note: NotRequired[str]
    links: NotRequired[List]


class OutcomeLine2(TypedDict):
    id: str
    when: str
    team: NotRequired[str]
    outcome: NotRequired[TeamOutcome]
    quality: List
    note: NotRequired[str]
    outcome_note: NotRequired[str]
    links: NotRequired[List]


class OutcomeLine3(TypedDict):
    id: str
    when: str
    team: NotRequired[str]
    outcome: NotRequired[TeamOutcome]
    quality: NotRequired[List]
    note: str
    outcome_note: NotRequired[str]
    links: NotRequired[List]


OutcomeLine = Union[OutcomeLine1, OutcomeLine2, OutcomeLine3]


GrowthLine = TypedDict(
    'GrowthLine',
    {
        'when': str,
        'team': str,
        'kind': GrowthKind,
        'primitive': str,
        'status': NotRequired[GrowthStatus],
        'class': NotRequired[GrowthClass],
    },
)


ExamKind = Literal[
    'trigger',
    'value-added',
    'capability',
    'regression',
    'nuance',
    'reference-use',
    'static',
]


ExamStatus = Literal['written', 'run', 'imported']


ExamGrader = Literal['program', 'model-blind', 'checker', 'person']


Baseline = TypedDict(
    'Baseline',
    {
        'pass': NotRequired[int],
        'total': NotRequired[int],
        'rate': NotRequired[float],
        'arm': NotRequired[str],
    },
)


ExamLine = TypedDict(
    'ExamLine',
    {
        'when': str,
        'team': str,
        'subject': str,
        'exam': str,
        'kind': ExamKind,
        'status': ExamStatus,
        'subject_version': NotRequired[str],
        'exam_version': NotRequired[str],
        'pass': NotRequired[int],
        'total': NotRequired[int],
        'rate': NotRequired[float],
        'trials': NotRequired[int],
        'model': NotRequired[str],
        'baseline': NotRequired[Baseline],
        'graders': NotRequired[List[ExamGrader]],
        'cases_by': NotRequired[str],
        'run_by': NotRequired[str],
    },
)


RefKind = Literal['paper', 'book', 'report', 'article', 'standard', 'dataset', 'talk']


RefVerdict = Literal['use', 'use-with-care', 'background', 'do-not-use']


RefStatus = Literal['proposed', 'active', 'superseded', 'retired']


JurisdictionItem = str


class ReferenceCard(TypedDict):
    ref: str
    title: str
    kind: RefKind
    original: str
    retrieved: str
    read_when: str
    verdict: RefVerdict
    recheck: str
    status: RefStatus
    jurisdiction: NotRequired[List[JurisdictionItem]]
    year: NotRequired[Union[int, str]]
    authors: NotRequired[Union[str, List[str]]]
    url: NotRequired[str]
    identifier: NotRequired[str]
    edition: NotRequired[Union[str, int, float]]
    archived: NotRequired[str]
    claims_as_of: NotRequired[str]
    not_for: NotRequired[str]
    evidence: NotRequired[str]
    recheck_on: NotRequired[List[str]]
    conflicts_with: NotRequired[List[str]]
    superseded_by: NotRequired[str]
    read_by: NotRequired[Dict[str, Any]]


Consent = TypedDict(
    'Consent',
    {
        'setting': Literal['allowed', 'ask_first', 'off'],
        'from': str,
        'rule': NotRequired[str],
        'action': NotRequired[str],
        'args_sha256': NotRequired[str],
        'options_sha256': NotRequired[str],
    },
)


class ExpectationOutcome(TypedDict):
    text: str
    met: Literal['yes', 'partly', 'no', 'unclear']
    by: str
    at: str


class ResponseExpectation(TypedDict):
    item: str
    text: str
    check_at: str


class Expect(TypedDict):
    text: str
    check_at: str


class RespondRequest(TypedDict):
    item: str
    verb: ResponseType
    revision: int
    args: NotRequired[Dict[str, Any]]
    text: NotRequired[str]
    until: NotRequired[str]
    by: str
    surface: Surface
    at: NotRequired[str]
    idempotency_key: NotRequired[str]
    expect: NotRequired[Expect]


class ConfidenceBasis(TypedDict):
    margin: NotRequired[Confidence]
    flips_if: NotRequired[str]
    facts_read: NotRequired[bool]
    run_cap: NotRequired[Confidence]


class Decision(TypedDict):
    question: str
    options: NotRequired[List[Union[str, Option]]]
    recommendation: NotRequired[Optional[str]]
    confidence: NotRequired[Confidence]
    confidence_basis: NotRequired[ConfidenceBasis]


LastResponse = TypedDict(
    'LastResponse',
    {
        'type': ResponseType,
        'by': str,
        'at': str,
        'surface': Surface,
        'revision': int,
        'key': NotRequired[str],
        'from': NotRequired[State],
        'after': NotRequired[Optional[str]],
        'option': NotRequired[str],
        'until': NotRequired[Literal['on_change']],
    },
)


class RoutedData(TypedDict):
    route: Literal['auto', 'shown', 'logged']
    action_class: ActionClass
    reversibility: Literal['two_way', 'one_way', 'unknown']
    consent: Consent
    risk: NotRequired[Literal['low', 'medium', 'high', 'uncalibrated']]
    coverage: NotRequired[Literal['direct', 'adjacent', 'none']]
    revision: int


RespondedData = VerbInvocation


class RoutedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.routed']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: RoutedData


class RespondedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.responded']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: RespondedData


class OverriddenEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.overridden']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: OverriddenData


class Expectation(TypedDict):
    text: str
    check_at: str
    key: str
    revision: int
    by: str
    at: str
    outcome: NotRequired[ExpectationOutcome]


class Item(TypedDict):
    id: str
    dedupe_key: str
    revision: int
    state: State
    band: NotRequired[
        Literal['decide', 'unblock', 'review', 'reply', 'deadline', 'risk', 'awareness']
    ]
    severity: NotRequired[Literal['interrupt', 'today', 'review', 'fyi']]
    labels: NotRequired[List[str]]
    title: str
    ask: str
    ask_verbatim: NotRequired[str]
    why_now: str
    if_ignored: NotRequired[str]
    said: NotRequired[Said]
    decision: NotRequired[Optional[Decision]]
    action_request: NotRequired[ActionRequest]
    allowed_responses: NotRequired[List[ResponseType]]
    action_class: NotRequired[ActionClass]
    reversibility: NotRequired[Literal['two_way', 'one_way', 'unknown']]
    route: NotRequired[Literal['auto', 'shown', 'logged']]
    consent: NotRequired[Consent]
    predicted_objection: NotRequired[PredictedObjection]
    review: NotRequired[List[ReviewItem]]
    raised_by: str
    owner: NotRequired[str]
    session: NotRequired[Session]
    url: NotRequired[Optional[str]]
    links: NotRequired[List[Link]]
    tier: NotRequired[Literal['tap', 'browser', 'session', 'physical', 'mac-only']]
    minutes: NotRequired[Optional[int]]
    prompt: NotRequired[Optional[str]]
    machine: NotRequired[Optional[str]]
    unblocks: NotRequired[List[str]]
    source: NotRequired[Optional[str]]
    due: NotRequired[str]
    expires_at: NotRequired[str]
    on_expiry: NotRequired[Literal['stay_open', 'cancel']]
    remind_at: NotRequired[str]
    reminder: NotRequired[Reminder]
    attention: NotRequired[Attention]
    last_response: NotRequired[LastResponse]
    expectation: NotRequired[Expectation]
    created: str
    updated: str
    ext: NotRequired[Dict[str, Dict[str, Any]]]


class SubmittedData(TypedDict):
    item: Item


class SubmittedEvent(TypedDict):
    specversion: Literal['1.0']
    id: str
    source: str
    type: Literal['equerry.item.submitted']
    subject: str
    time: str
    datacontenttype: NotRequired[Literal['application/json']]
    dataschema: NotRequired[str]
    data: SubmittedData


Event = Union[
    SubmittedEvent,
    RevisedEvent,
    AnnotatedEvent,
    RoutedEvent,
    RespondedEvent,
    StateChangedEvent,
    DeliveredEvent,
    RefusedEvent,
    WokeEvent,
    SourceCheckedEvent,
    OverriddenEvent,
]


class DeskSnapshot(TypedDict):
    schema_: Literal['equerry-desk-snapshot/1']
    generated_at: str
    machine: NotRequired[str]
    budget: NotRequired[int]
    counts: NotRequired[Dict[str, int]]
    needs_you: List[Item]
    more: NotRequired[List[Item]]
    later: NotRequired[List[Item]]
    log: NotRequired[List[Dict[str, Any]]]
    sources: NotRequired[List[Source]]
    applied: NotRequired[List[str]]
