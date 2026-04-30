# `agents/openai.yaml`

`agents/openai.yaml` stores optional UI metadata for a skill. Keep routing metadata in
`SKILL.md`; keep product-facing labels, icons, and starter prompts here.

## Minimal example

```yaml
interface:
  display_name: "Skill Creator"
  short_description: "Create or update Codex skills"
  default_prompt: "Use $skill-creator to create or update a Codex skill."
```

## Extended example

```yaml
interface:
  display_name: "Optional user-facing name"
  short_description: "Optional user-facing description"
  default_prompt: "Use $skill-name to help with this task."
  icon_small: "./assets/small-400px.png"
  icon_large: "./assets/large-logo.svg"
  brand_color: "#3B82F6"

dependencies:
  tools:
    - type: "mcp"
      value: "github"
      description: "GitHub MCP server"
      transport: "streamable_http"
      url: "https://api.githubcopilot.com/mcp/"

policy:
  allow_implicit_invocation: true
```

## Structure

- Allowed top-level keys: `interface`, `dependencies`, `policy`.
- Quote string values and keep keys unquoted.
- When this file exists in a skill managed by `skill-creator`, always include
  `interface.display_name` and `interface.short_description`.
- `scripts/generate_openai_yaml.py` generates a default `interface.default_prompt`.
  Keep it if a generic launcher is enough, or override it with a more task-specific prompt.
- Regeneration preserves existing `dependencies`, `policy`, and any optional interface
  fields unless you explicitly override the same keys.

## Interface fields

- `interface.display_name`: Required when `agents/openai.yaml` exists. Human-facing title
  shown in skill lists and chips.
- `interface.short_description`: Required when `agents/openai.yaml` exists. Keep it between
  25 and 64 characters so it fits UI surfaces.
- `interface.default_prompt`: Recommended. If present, it must explicitly mention the skill
  as `$skill-name`, for example `Use $skill-name to draft a concise weekly status update.`
- `interface.icon_small`: Optional relative path to a small icon asset inside the skill
  folder, usually under `./assets/`.
- `interface.icon_large`: Optional relative path to a larger logo asset inside the skill
  folder, usually under `./assets/`.
- `interface.brand_color`: Optional accent color in `#RRGGBB` format.

## Workflow

1. Read `SKILL.md` and draft the user-facing `display_name`, `short_description`, and
   `default_prompt`.
2. Generate or refresh metadata with:

```powershell
py -3 .\scripts\generate_openai_yaml.py <path\to\skill-folder> --interface key=value
```

3. Run `py -3 .\scripts\quick_validate.py <path\to\skill-folder>` after editing `SKILL.md`
   or `agents/openai.yaml`.
