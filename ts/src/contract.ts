// The equerry desk contract as Zod schemas, generated from equerry/schemas/equerry.schema.json.
// Do not edit: run `npm run generate`. Each definition is a schema and a type of the same name.
// Writers validate with these; readers of the event log should not (unknown types and fields are skipped).
import { z } from "zod";

export const ActionClass = z.enum(["spend","delete","message_person","publish","merge_outside_orgs","secret_or_account_change","create_agent_primitive","grant_permission","schedule","read_sensitive_field","reversible","unknown"]).describe("The consent class, decided by a rule. See docs/consent-table.md.");
export type ActionClass = z.infer<typeof ActionClass>;

export const Actor = z.object({ "id": z.string().min(1).describe("principal, secretary, gate, tick, meta-judge, or <kind>:<name> (session:release-bot, adapter:openloops)."), "kind": z.enum(["principal","secretary","session","team","representative","reviewer","meta-judge","gate","tick","adapter","observer"]), "name": z.string().optional() }).strict().describe("Who wrote something. Items and events carry the id only; this is its record.");
export type Actor = z.infer<typeof Actor>;

export const AnnotatedData = z.object({ "field": z.enum(["predicted_objection","review","attention","labels","remind_at"]), "value": z.any(), "by": z.string() }).strict();
export type AnnotatedData = z.infer<typeof AnnotatedData>;

export const Confidence = z.enum(["low","moderate","high"]).describe("Ordinal confidence; combined by the weakest factor. The gate requires high for route auto and never widens a route on it.");
export type Confidence = z.infer<typeof Confidence>;

export const DeliveredData = z.object({ "channel": z.string().describe("desk, brief, push, voice ..."), "level": z.enum(["L0","L1","L2","L3","L4"]).optional(), "brief_id": z.string().optional(), "revision": z.number().int().gte(1) }).strict();
export type DeliveredData = z.infer<typeof DeliveredData>;

export const Option = z.object({ "id": z.string(), "label": z.string(), "effect": z.string().optional(), "action_class": ActionClass.optional(), "reversibility": z.enum(["two_way","one_way","unknown"]).optional() }).strict();
export type Option = z.infer<typeof Option>;

export const Reminder = z.object({ "intent": z.string().describe("What to do, in the principal's words."), "verbatim": z.string().optional(), "trigger": z.object({ "kind": z.enum(["time","window","event","none"]), "at": z.string().datetime({ offset: true }).optional(), "window": z.object({ "start": z.string().datetime({ offset: true }), "end": z.string().datetime({ offset: true }) }).strict().optional(), "event": z.object({ "source": z.string(), "match": z.string() }).strict().optional(), "tz": z.string().describe("IANA zone.").optional(), "floating": z.boolean().default(false), "rrule": z.string().optional(), "fallback": z.object({ "after": z.string().optional(), "to": z.string().optional() }).optional() }).strict(), "channel": z.object({ "start": z.enum(["L0","L1","L2","L3","L4"]).optional(), "max": z.enum(["L0","L1","L2","L3","L4"]).optional(), "respect_quiet_hours": z.boolean().default(true) }).strict().optional(), "done_when": z.string().describe("A shell predicate; passing means done.").optional(), "echo": z.string().describe("The one line confirmed at capture.").optional(), "snoozes": z.number().int().gte(0).default(0) }).strict();
export type Reminder = z.infer<typeof Reminder>;

export const ResponseType = z.enum(["accept","edit","respond","ignore","later"]);
export type ResponseType = z.infer<typeof ResponseType>;

export const State = z.enum(["submitted","working","input-required","completed","failed","canceled","rejected"]).describe("A2A task state names.");
export type State = z.infer<typeof State>;

export const Surface = z.enum(["tap","push_action","voice","terminal","gate","tick"]).describe("Where a response or change came from. Only tap, push_action, voice and terminal are the principal's surfaces; gate and tick are automated.");
export type Surface = z.infer<typeof Surface>;

export const Item = z.object({ "id": z.string().min(1).describe("Stable id. owner/repo#N when the item is a GitHub issue or PR (the same rule as openloops' Task.id); otherwise itm-<ULID>. Written by the store on submit."), "dedupe_key": z.string().min(1).describe("What makes two submissions the same item: a canonical URL, or a hash of session id + question. Only open items are matched."), "revision": z.number().int().gte(1).describe("Counts changes to what the principal would have to decide again (ask, decision, action_request, action_class). Written by the store. Annotations and attention do not bump it."), "state": State, "band": z.enum(["decide","unblock","review","reply","deadline","risk","awareness"]).describe("What kind of need, from the brief's classes.").default("awareness"), "severity": z.enum(["interrupt","today","review","fyi"]).describe("How loudly it may reach the principal; maps to the push ladder.").default("fyi"), "labels": z.array(z.string()).refine((arr) => arr.every((item, i) => arr.indexOf(item) == i), "All items must be unique!").describe("Free tags with a few known ones: hire, escalate, manual-task, likely-done, stale.").default([]), "title": z.string().min(1).describe("Verb first, at most about 12 words. Same as Task.title."), "ask": z.string().min(1).describe("The one imperative line: what the principal is asked to do. Same as Task.ask."), "ask_verbatim": z.string().describe("The requester's own words, clipped, quoted, never paraphrased.").optional(), "why_now": z.string().min(1).describe("Why this needs the principal now, in at most about 15 words."), "if_ignored": z.string().describe("What happens if nobody acts.").optional(), "said": z.object({ "at": z.union([z.string().datetime({ offset: true }), z.null()]), "basis": z.string().describe("transcript, registry, ledger heading, issue, upper bound ...") }).strict().describe("When the underlying claim was made, never restamped: the age of the claim.").optional(), "decision": z.any().superRefine((x, ctx) => {
    const schemas = [z.null(), z.object({ "question": z.string(), "options": z.array(z.any().superRefine((x, ctx) => {
    const schemas = [z.string(), Option];
    const { errors, failed } = schemas.reduce<{
      errors: z.core.$ZodIssue[];
      failed: number;
    }>(
      ({ errors, failed }, schema) =>
        ((result) =>
          result.error
            ? {
                errors: [...errors, ...result.error.issues],
                failed: failed + 1,
              }
            : { errors, failed })(
          schema.safeParse(x),
        ),
      { errors: [], failed: 0 },
    );
    const passed = schemas.length - failed;
    if (passed !== 1) {
      ctx.addIssue(errors.length ? {
        path: [],
        code: "invalid_union",
        errors: [errors],
        message: "Invalid input: Should pass single schema. Passed " + passed,
      } : {
        path: [],
        code: "custom",
        errors: [errors],
        message: "Invalid input: Should pass single schema. Passed " + passed,
      });
    }
  })).optional(), "recommendation": z.union([z.string().describe("An option id, or a line of text; null when the producer has none."), z.null().describe("An option id, or a line of text; null when the producer has none.")]).describe("An option id, or a line of text; null when the producer has none.").optional(), "confidence": Confidence.optional(), "confidence_basis": z.object({ "margin": Confidence.optional(), "flips_if": z.string().describe("The fact that would flip the choice.").optional(), "facts_read": z.boolean().describe("Whether the deciding facts were read in this run.").optional(), "run_cap": Confidence.optional() }).strict().describe("The three factors; confidence is the weakest of them, never a sum.").optional() }).strict()];
    const { errors, failed } = schemas.reduce<{
      errors: z.core.$ZodIssue[];
      failed: number;
    }>(
      ({ errors, failed }, schema) =>
        ((result) =>
          result.error
            ? {
                errors: [...errors, ...result.error.issues],
                failed: failed + 1,
              }
            : { errors, failed })(
          schema.safeParse(x),
        ),
      { errors: [], failed: 0 },
    );
    const passed = schemas.length - failed;
    if (passed !== 1) {
      ctx.addIssue(errors.length ? {
        path: [],
        code: "invalid_union",
        errors: [errors],
        message: "Invalid input: Should pass single schema. Passed " + passed,
      } : {
        path: [],
        code: "custom",
        errors: [errors],
        message: "Invalid input: Should pass single schema. Passed " + passed,
      });
    }
  }).describe("The decision requested, same shape and name as openloops' Task.decision. Null when nothing is to be chosen.").optional(), "action_request": z.object({ "action": z.string().describe("A verb the acting session understands: merge_pr, admit_primitive, send_message ..."), "args": z.record(z.string(), z.any()).optional() }).strict().describe("What will be done on accept (Agent Inbox's action_request). Absent when accepting only acknowledges.").optional(), "allowed_responses": z.array(ResponseType).min(1).refine((arr) => arr.every((item, i) => arr.indexOf(item) == i), "All items must be unique!").default(["accept","edit","respond","ignore","later"]), "action_class": ActionClass.optional(), "reversibility": z.enum(["two_way","one_way","unknown"]).describe("Written by the gate from the rule table, never by a model.").optional(), "route": z.enum(["auto","shown","logged"]).describe("The gate's verdict: acted without the principal, shown on the desk, or logged under tolerance.").optional(), "predicted_objection": z.object({ "risk": z.enum(["low","medium","high","uncalibrated"]), "coverage": z.enum(["direct","adjacent","none"]), "reason": z.string().optional(), "instead": z.string().describe("What the principal would likely say instead.").optional(), "settle": z.string().describe("The one question to the principal that would settle the verdict; most useful on a medium risk.").optional(), "sources": z.array(z.string()).describe("Record lines the reason cites.").optional(), "by": z.string(), "at": z.string().datetime({ offset: true }).optional() }).strict().describe("The representative's note. Written only by the representative.").optional(), "review": z.array(z.object({ "concern": z.string(), "severity": z.enum(["blocker","major","minor","note"]), "summary": z.string(), "ref": z.string().optional(), "by": z.string() }).strict()).describe("Findings from managers by concern, in the one opinion schema, by reference.").default([]), "raised_by": z.string().min(1).describe("Actor id of the producer: a session, a team lead's calling session, the meta-judge, the tick, an adapter."), "owner": z.string().describe("Who holds the decision right.").default("principal"), "session": z.object({ "id": z.string(), "name": z.string().optional(), "cwd": z.string().optional() }).strict().describe("The session to resume with the response, if any.").optional(), "url": z.union([z.string().describe("The item's own page (issue, PR, artifact). Same as Task.url."), z.null().describe("The item's own page (issue, PR, artifact). Same as Task.url.")]).describe("The item's own page (issue, PR, artifact). Same as Task.url.").optional(), "links": z.array(z.object({ "label": z.string(), "url": z.string(), "kind": z.string().optional() })).describe("Evidence, artifacts first, the item itself last. Same as Task.links.").default([]), "tier": z.enum(["tap","browser","session","physical","mac-only"]).describe("Where the principal does it. Same vocabulary as Task.tier.").optional(), "minutes": z.union([z.number().int().gte(0).describe("Estimate. Same as Task.minutes."), z.null().describe("Estimate. Same as Task.minutes.")]).describe("Estimate. Same as Task.minutes.").optional(), "prompt": z.union([z.string().describe("Paste-ready request for a coding session. Same as Task.prompt."), z.null().describe("Paste-ready request for a coding session. Same as Task.prompt.")]).describe("Paste-ready request for a coding session. Same as Task.prompt.").optional(), "machine": z.union([z.string().describe("Machine the item concerns. Same as Task.machine."), z.null().describe("Machine the item concerns. Same as Task.machine.")]).describe("Machine the item concerns. Same as Task.machine.").optional(), "unblocks": z.array(z.string()).describe("Ids this item unblocks. Same as Task.unblocks.").default([]), "source": z.union([z.string().describe("How the item was found (adapter or producer name). Same as Task.source."), z.null().describe("How the item was found (adapter or producer name). Same as Task.source.")]).describe("How the item was found (adapter or producer name). Same as Task.source.").optional(), "due": z.string().datetime({ offset: true }).describe("A date that passes without action.").optional(), "expires_at": z.string().datetime({ offset: true }).optional(), "on_expiry": z.enum(["stay_open","cancel"]).default("stay_open"), "remind_at": z.string().datetime({ offset: true }).describe("Set by later; the tick wakes the item at this time.").optional(), "reminder": Reminder.optional(), "attention": z.object({ "seen_at": z.string().datetime({ offset: true }).optional(), "seen_revision": z.number().int().gte(1).optional(), "shown_count": z.number().int().gte(0).optional() }).strict().describe("The shown-ledger for this item, per revision.").default({}), "last_response": z.object({ "type": ResponseType, "by": z.string(), "at": z.string().datetime({ offset: true }), "surface": Surface, "revision": z.number().int().gte(1) }).strict().describe("Copy of the latest response, for snapshots. The response events are the record.").optional(), "created": z.string().datetime({ offset: true }), "updated": z.string().datetime({ offset: true }), "ext": z.record(z.string(), z.record(z.string(), z.any())).describe("Source-specific passthrough, namespaced by source, e.g. ext.openloops.pattern. Nothing equerry reads.").default({}) }).strict().describe("One request for the principal's attention, on the desk. The contract every surface renders. See docs/item.md.");
export type Item = z.infer<typeof Item>;

export const DeskSnapshot = z.object({ "schema": z.literal("equerry-desk-snapshot/1"), "generated_at": z.string().datetime({ offset: true }), "machine": z.string().optional(), "budget": z.number().int().gte(0).optional(), "counts": z.record(z.string(), z.number().int().gte(0)).optional(), "needs_you": z.array(Item).describe("Shown, ranked, at most budget."), "more": z.array(Item).describe("Needing the principal, past the budget.").optional(), "later": z.array(Item).describe("Hidden by later until remind_at.").optional(), "log": z.array(z.record(z.string(), z.any())).describe("Recent events, as read (not validated).").optional(), "sources": z.array(z.object({ "name": z.string(), "ok": z.boolean(), "checked_at": z.string().datetime({ offset: true }).optional(), "reason": z.string().optional() })).optional(), "applied": z.array(z.string()).describe("Idempotency keys already applied.").optional() }).describe("What a surface reads: the items that need the principal, ranked and cut to a budget. Open to sections an instance adds.");
export type DeskSnapshot = z.infer<typeof DeskSnapshot>;

export const OverriddenData = z.object({ "undone": z.enum(["revert","close","delete","reopen","edit","other"]).describe("What the principal did to the agent's action."), "target": z.string().min(1).describe("The URL or reference of what was undone."), "item": z.string().describe("The item id, when one exists.").optional(), "by": z.string().describe("Actor id of the observer that saw it."), "observed_via": z.string().describe("Where it was seen: github, git, terminal ...").optional(), "detail": z.string().optional() }).strict().describe("An override of an agent's action seen outside any principal surface (a reverted commit, a closed PR, a deleted branch). Written by an observer, never a response: subject is the item id when one exists, else the canonical URL of what was undone.");
export type OverriddenData = z.infer<typeof OverriddenData>;

export const RefusedData = z.object({ "reason": z.enum(["stale_revision","not_allowed","not_principal_surface","key_conflict","terminal_state","off_by_consent"]), "verb": z.string().optional(), "idempotency_key": z.string().optional(), "by": z.string(), "surface": z.string().optional(), "detail": z.string().optional() }).strict();
export type RefusedData = z.infer<typeof RefusedData>;

export const VerbInvocation = z.object({ "item": z.string().min(1).describe("The item id."), "verb": ResponseType, "revision": z.number().int().gte(1).describe("The item revision the principal saw."), "args": z.record(z.string(), z.any()).describe("edit: the edited action args; accept: optional chosen option {option}.").optional(), "text": z.string().describe("respond: the text for the producer.").optional(), "until": z.string().describe("later: a date-time, or on_change.").optional(), "by": z.string(), "surface": Surface, "at": z.string().datetime({ offset: true }).describe("When the principal answered, as the surface saw it. Orders responses that arrive together.").optional(), "idempotency_key": z.string().min(8).describe("sha256 of the canonical JSON of [item, revision, verb, args, text, until], hex, first 32 characters (equerry.verbs.idempotency_key).") }).strict().describe("A response from a principal surface, as recorded in responses/<idempotency_key>.json. The responded event's data is the same object.");
export type VerbInvocation = z.infer<typeof VerbInvocation>;

export const RespondedData = VerbInvocation;
export type RespondedData = z.infer<typeof RespondedData>;

export const RevisedData = z.object({ "revision": z.number().int().gte(2), "patch": z.array(z.any()).describe("RFC 6902 JSON Patch from the previous revision."), "reason": z.string().optional(), "by": z.string() }).strict();
export type RevisedData = z.infer<typeof RevisedData>;

export const RoutedData = z.object({ "route": z.enum(["auto","shown","logged"]), "action_class": ActionClass, "reversibility": z.enum(["two_way","one_way","unknown"]), "consent": z.object({ "setting": z.enum(["allowed","ask_first","off"]), "from": z.string().describe("default, consent.yaml, consent.yaml#rule-id, or letter:<team>"), "rule": z.string().describe("Id of the classification rule that chose the class.").optional() }).strict(), "risk": z.enum(["low","medium","high","uncalibrated"]).optional(), "coverage": z.enum(["direct","adjacent","none"]).optional(), "revision": z.number().int().gte(1) }).strict().describe("The gate's verdict, which is also the consent table's log line.");
export type RoutedData = z.infer<typeof RoutedData>;

export const SourceCheckedData = z.object({ "source": z.string(), "ok": z.boolean(), "reason": z.string().optional() }).strict();
export type SourceCheckedData = z.infer<typeof SourceCheckedData>;

export const StateChangedData = z.object({ "from": z.union([State, z.null()]), "to": State, "cause": z.enum(["submit","gate","verb","receipt","raiser","tick"]), "by": z.string(), "reason": z.string().optional() }).strict();
export type StateChangedData = z.infer<typeof StateChangedData>;

export const SubmittedData = z.object({ "item": Item }).strict();
export type SubmittedData = z.infer<typeof SubmittedData>;

export const WokeData = z.object({ "remind_at": z.string().datetime({ offset: true }), "trigger": z.string().optional() }).strict();
export type WokeData = z.infer<typeof WokeData>;

export const Event = z.object({ "specversion": z.literal("1.0"), "id": z.string().min(1).describe("Unique within source. Deterministic when the event is derived from an idempotent cause (a response's idempotency key)."), "source": z.string().min(1).describe("URI-reference of the writer, e.g. /equerry/desk/<machine-id> or /equerry/gate."), "type": z.string().regex(new RegExp("^equerry\\.")).describe("Reverse-DNS event type; one branch of oneOf per type."), "subject": z.string().describe("The item id, for every equerry.item.* event.").optional(), "time": z.string().datetime({ offset: true }), "datacontenttype": z.literal("application/json").optional(), "dataschema": z.string().optional(), "data": z.record(z.string(), z.any()) }).and(z.any().superRefine((x, ctx) => {
    const schemas = [z.object({ "type": z.literal("equerry.item.submitted"), "data": SubmittedData, "subject": z.string().min(1) }).describe("type equerry.item.submitted"), z.object({ "type": z.literal("equerry.item.revised"), "data": RevisedData, "subject": z.string().min(1) }).describe("type equerry.item.revised"), z.object({ "type": z.literal("equerry.item.annotated"), "data": AnnotatedData, "subject": z.string().min(1) }).describe("type equerry.item.annotated"), z.object({ "type": z.literal("equerry.item.routed"), "data": RoutedData, "subject": z.string().min(1) }).describe("type equerry.item.routed"), z.object({ "type": z.literal("equerry.item.responded"), "data": RespondedData, "subject": z.string().min(1) }).describe("type equerry.item.responded"), z.object({ "type": z.literal("equerry.item.state_changed"), "data": StateChangedData, "subject": z.string().min(1) }).describe("type equerry.item.state_changed"), z.object({ "type": z.literal("equerry.item.delivered"), "data": DeliveredData, "subject": z.string().min(1) }).describe("type equerry.item.delivered"), z.object({ "type": z.literal("equerry.item.refused"), "data": RefusedData, "subject": z.string().min(1) }).describe("type equerry.item.refused"), z.object({ "type": z.literal("equerry.item.woke"), "data": WokeData, "subject": z.string().min(1) }).describe("type equerry.item.woke"), z.object({ "type": z.literal("equerry.source.checked"), "data": SourceCheckedData }).describe("type equerry.source.checked"), z.object({ "type": z.literal("equerry.item.overridden"), "subject": z.string().min(1), "data": OverriddenData }).describe("type equerry.item.overridden")];
    const { errors, failed } = schemas.reduce<{
      errors: z.core.$ZodIssue[];
      failed: number;
    }>(
      ({ errors, failed }, schema) =>
        ((result) =>
          result.error
            ? {
                errors: [...errors, ...result.error.issues],
                failed: failed + 1,
              }
            : { errors, failed })(
          schema.safeParse(x),
        ),
      { errors: [], failed: 0 },
    );
    const passed = schemas.length - failed;
    if (passed !== 1) {
      ctx.addIssue(errors.length ? {
        path: [],
        code: "invalid_union",
        errors: [errors],
        message: "Invalid input: Should pass single schema. Passed " + passed,
      } : {
        path: [],
        code: "custom",
        errors: [errors],
        message: "Invalid input: Should pass single schema. Passed " + passed,
      });
    }
  })).describe("One line of the desk's append-only event log: a CloudEvents 1.0 event in JSON format. Consumers treat equal (source, id) as duplicates. One branch of oneOf per type. See docs/item.md.");
export type Event = z.infer<typeof Event>;
