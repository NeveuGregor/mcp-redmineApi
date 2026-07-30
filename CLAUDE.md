# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Overview

This is an MCP (Model Context Protocol) server implementation for Redmine integration. It provides tools for Claude Desktop and Claude CLI to interact with Redmine instances via their REST API.

## Development Environment

### Python Project Setup
This is a **Python 3.9+ project** using:
- **MCP framework** for server implementation
- **Pydantic** for configuration validation
- **python-dotenv** for environment management
- **requests** for Redmine API communication

### Common Development Commands
```bash
# Install dependencies
pip3 install -r requirements.txt

# Run the MCP server
python3 -m src.main

# Test configuration
python3 -c "from src.config import config; print(f'✅ URL: {config.redmine_url}')"

# Test Redmine connection
python3 -c "from src.redmine_client import RedmineClient; client = RedmineClient(); print(f'✅ Projets: {len(client.get_projects())}')"

# Run in debug mode
DEBUG=true python3 -m src.main
```

## Architecture

### MCP Server Structure
- **Entry point**: `src/main.py` - Initializes and runs the async MCP server
- **Server core**: `src/server.py` - Defines the `RedmineMCPServer` class with tool registration
- **Configuration**: `src/config.py` - Pydantic-based configuration with `.env` validation
- **API client**: `src/redmine_client.py` - Handles HTTP communication with Redmine REST API
- **Data models**: `src/models.py` - Pydantic models for Redmine entities

### Tool Implementation Pattern
Tools are organized in `src/tools/` with a consistent async pattern:
- Each tool is a separate module (`list_projects.py`, `search_issues.py`, `get_issue.py`, `create_issue.py`, `update_issue.py`, `add_time_entry.py`, `get_metadata.py`, `list_users.py`)
- Each tool is an `async def` returning a string; errors are raised as `RedmineError` (`src/errors.py`)
- `src/server.py` registers every function in `_TOOLS` via the `tool_handler` decorator for MCP protocol compliance
- `_USER_TOOLS` (`list_users`) is appended in `setup_tools()` only when `REDMINE_EXPOSE_USERS` is set — the decision is made at instantiation, not at import

### Configuration Management
- **Environment variables** loaded from `.env` file
- **Required settings**:
  - `REDMINE_URL`: Base URL of Redmine instance
  - `REDMINE_API_KEY`: API authentication key
- **Optional settings**:
  - `REDMINE_DEFAULT_PROJECT_ID`: Default project for issue creation
  - `REDMINE_TIMEOUT`: HTTP request timeout (default: 30s)
  - `REDMINE_EXPOSE_USERS`: Expose Redmine identities (default: `false`)
  - `DEBUG`: Enable verbose logging

## Redmine API Integration

### Authentication
- Uses API key authentication via HTTP headers
- Key obtained from Redmine user account settings

### Available Operations
1. **list_projects**: Lists accessible projects
2. **search_issues**: Searches issues by criteria
3. **get_issue**: Full detail of an issue (journals + attachments)
4. **create_issue**: Creates issues with full parameter support (+ optional file attachments)
5. **update_issue**: Updates an existing issue
6. **add_time_entry**: Logs time on an issue or project
7. **get_metadata**: Trackers, statuses (+ users if `REDMINE_EXPOSE_USERS`)
8. **list_users**: Lists/searches users — **registered only if `REDMINE_EXPOSE_USERS`**

File uploads (via `attach_file`) are gated by the `REDMINE_UPLOAD_DIRS` allow-list.

### Identity exposure (`REDMINE_EXPOSE_USERS`)

Default `false`. When off, `_scrub()` in `redmine_client.py` recursively strips
`author` / `assigned_to` / `user` from every response body **before** Pydantic
parsing — including error bodies via `_extract_error_details`, which reach the
model through `RedmineError.user_message()`. `search_users` raises
`PermissionError` without issuing the request.
The gate lives in the client layer, so identities never transit through the
process — do not "fix" a missing assignee by re-adding it at the formatting layer.

Write-side `assigned_to_id` is unaffected in both modes. In restricted mode a
rendered "Assigned to" line is **omitted** rather than showing "Unassigned",
which would be false. `RedmineJournal.user` and `RedmineTimeEntry.user` are
`Optional` for this reason — any new model field carrying an identity must be too.

### Error Handling
- Network timeouts configurable via `REDMINE_TIMEOUT`
- API errors wrapped with descriptive messages
- Invalid configuration caught at startup via Pydantic validators

## MCP Server Configuration

### Claude Desktop Integration
Configuration location varies by OS:
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`

### Claude CLI Integration
Add server using:
```bash
claude mcp add redmine --scope local python3 -m src.main --cwd /absolute/path/to/redmine-mcp
```

## Testing Strategy

### Unit Tests
Test files in `tests/` directory:
- `test_client.py` - Tests for Redmine API client

### Integration Testing
Manual verification commands:
```bash
# Verify environment loading
python3 -c "from src.config import config; print(vars(config))"

# Test API connectivity
python3 -c "from src.redmine_client import RedmineClient; RedmineClient().test_connection()"

# Validate MCP server startup
python3 -m src.main --test
```