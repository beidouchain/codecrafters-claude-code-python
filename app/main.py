import argparse
import itertools
import json
import os
import subprocess
import sys
from typing import List

from openai import OpenAI
from openai.types.chat import (
    ChatCompletionMessageParam,
    ChatCompletionToolUnionParam,
    ChatCompletionUserMessageParam,
    ChatCompletionFunctionToolParam,
)

API_KEY = os.getenv("OPENROUTER_API_KEY")
BASE_URL = os.getenv("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")


def log(message: str) -> None:
    print(f"[LOG] {message}", file=sys.stderr)


READ_TOOL: ChatCompletionFunctionToolParam = {
    "type": "function",
    "function": {
        "name": "Read",
        "description": "Read and return the contents of a file",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "The path to the file to read",
                }
            },
            "required": ["file_path"],
        },
    },
}

WRITE_TOOL: ChatCompletionFunctionToolParam = {
    "type": "function",
    "function": {
        "name": "Write",
        "description": "Write content to a file",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "The path of the file to write to",
                },
                "content": {
                    "type": "string",
                    "description": "The content to write to the file",
                },
            },
            "required": ["file_path", "content"],
        },
    },
}

BASH_TOOL: ChatCompletionFunctionToolParam = {
    "type": "function",
    "function": {
        "name": "Bash",
        "description": "Execute a shell command",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "The command to execute",
                }
            },
            "required": ["command"],
        },
    },
}


TOOLS: List[ChatCompletionToolUnionParam] = [READ_TOOL, WRITE_TOOL, BASH_TOOL]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("-p", required=True)
    args = p.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    user_message: ChatCompletionUserMessageParam = {"role": "user", "content": args.p}

    messages: List[ChatCompletionMessageParam] = [user_message]

    for iteration in itertools.count(1):
        chat = client.chat.completions.create(
            model="anthropic/claude-haiku-4.5",
            messages=messages,
            tools=TOOLS,
        )

        if not chat.choices or len(chat.choices) == 0:
            raise RuntimeError("no choices in response")

        response = chat.choices[0].message
        message_dict = {
            "role": response.role,
            "content": response.content,
        }

        if hasattr(response, "tool_calls") and response.tool_calls:
            message_dict["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": tc.type,
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in response.tool_calls
            ]

        messages.append(message_dict)
        if not message_dict.get("tool_calls"):
            print(response.content)
            break

        if response.content:
            log(f"[iteration {iteration}] {response.content}")

        for tc in response.tool_calls:
            args_dict = json.loads(tc.function.arguments)
            log(
                f"[iteration {iteration}] tool call: {tc.function.name}({tc.function.arguments})"
            )
            if tc.function.name == "Read":
                with open(args_dict["file_path"], "r") as f:
                    result = f.read()
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    }
                )
            elif tc.function.name == "Write":
                with open(args_dict["file_path"], "w") as f:
                    f.write(args_dict["content"])
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": f"Successfully wrote to {args_dict['file_path']}",
                    }
                )
            elif tc.function.name == "Bash":
                proc = subprocess.run(
                    args_dict["command"],
                    shell=True,
                    capture_output=True,
                    text=True,
                )
                output = proc.stdout + proc.stderr
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": output,
                    }
                )


if __name__ == "__main__":
    main()