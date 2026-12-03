# Configure a model provider

Both interactive modes use an OpenAI-compatible Chat Completions API with tool calling. Obtain an API key from the provider, check that your account has access to the model you want, and copy its API base URL from the provider's documentation. The provider sets its own usage limits and charges. Opening the example HTML report and using the default `scmut run` and `scmut report` commands are offline operations.

## Create a private configuration file

From the repository or release root, create a private directory and copy the example on first use. The guard preserves any existing configuration. Open the file in a text editor.

```bash
mkdir -p "$HOME/.config/scmut"
chmod 700 "$HOME/.config/scmut"
test -e "$HOME/.config/scmut/api.env" || (umask 077; cp api.env.example "$HOME/.config/scmut/api.env")
chmod 600 "$HOME/.config/scmut/api.env"
nano "$HOME/.config/scmut/api.env"
```

Use one assignment per line. Replace all three example values.

```dotenv
SCMUT_API_KEY='YOUR_API_KEY'
SCMUT_API_BASE_URL='https://api.example.org/v1'
SCMUT_API_MODEL='YOUR_MODEL_ID'
```

| Setting | Value to enter |
| --- | --- |
| `SCMUT_API_KEY` | Your provider-issued key. Keep it in the private file or environment. |
| `SCMUT_API_BASE_URL` | The API root for Chat Completions, including `/v1` if required. scMut appends `/chat/completions` if absent. Use HTTPS for remote providers. Plain HTTP is accepted only for loopback addresses. |
| `SCMUT_API_MODEL` | The provider's exact API identifier for a model with function/tool calling enabled for your account. |

## Select a configuration

Pass `--api-env "$HOME/.config/scmut/api.env"` to `scmut chat --backend api`. You can also set the three environment variables directly. `--base-url` and `--model` override the corresponding settings for a command. To switch accounts, pass the path to a different private file. [Example commands](quickstart.md)

The provider receives conversation text and tool results, which can include sample identifiers, input metadata and selected measurements. Use data your institution permits you to send to that provider. Keep credentials out of prompts, project files, screenshots and shared logs. Local session records may contain the questions and data you discussed. [Troubleshooting](troubleshooting.md)
