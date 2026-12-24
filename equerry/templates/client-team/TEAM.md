# Whom to call for what

The leader's page. Each row points to the thing's own index; nothing is copied here. Check it with `python -m equerry client check .`: it reports dead links, and expert repositories this page does not mention.

*unchecked* in a row means nobody on this team has used it yet.

## The client's repositories, and what may go in each

| Repository | Who reads it | What goes in | What never goes in |
|---|---|---|---|
| [{{repo}}](https://github.com/{{repo}}) (this one) | the principal only | plan, facts, questions, prices, strategy, correspondence | the client's source code, passwords, their customers' data |

[LATER.md](LATER.md) is the principal's strategy: this repository only, never one the client may read. A repository they may read goes under `shared` in [project.yaml](project.yaml) with what must never be in it, and the check reads it.

**A finding about a security weakness** goes in this repository only, as a fact in the register with the file and line, never the secret itself; tell the principal in the same reply. The principal decides how the client hears of it.

## Experts

<!-- experts-org: OWNER -->

| Expert | Good for | Call it when | Start at |
|---|---|---|---|

## Agents and skills

| Call | For | Through |
|---|---|---|
| `delivery-manager` | what was raised, agreed, waits, is done or was dropped; what needs the principal now | the Agent tool; it works from the pages under `followed` in [project.yaml](project.yaml) |
| `client-idea` skill | an idea or argument to raise with the client later | "client idea: ..."; it goes in [LATER.md](LATER.md) |
{{teams}}| `contradictor` | what does not hold in a plan, a price or a decision | the Agent tool |
| `checker` | one deliverable against one checklist, by someone who did not write it | the Agent tool |
| `navigator` | "do we already have something for this?" | the Agent tool |

## One way

The team reads from the experts and from equerry. Nothing about the client goes back into them. A general lesson may go back only after (1) a rewrite without client facts, and (2) the private-names check on the text, the commit message and the pull request.
