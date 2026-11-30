"""Manage ElevenLabs Knowledge Base for RAG.

This module handles uploading, listing, and managing knowledge base documents
that the VoiceDesk agent uses to answer FAQs via Retrieval-Augmented Generation.

Usage:
    # Upload a document
    python -m agent.knowledge_base upload docs/knowledge-base/clinic-faq.md

    # List all documents
    python -m agent.knowledge_base list

    # Trigger RAG indexing
    python -m agent.knowledge_base index <document_id>

    # Attach document to agent
    python -m agent.knowledge_base attach <document_id>

    # Upload all documents from a folder
    python -m agent.knowledge_base upload-folder docs/knowledge-base/

Environment Variables:
    ELEVENLABS_API_KEY: Required for all operations
    ELEVENLABS_AGENT_ID: Required for attach operation

Supported file formats: PDF, DOCX, TXT, MD, HTML, EPUB (max 20MB each)

References:
    https://elevenlabs.io/docs/eleven-agents/customization/knowledge-base
    https://elevenlabs.io/docs/eleven-agents/customization/knowledge-base/rag
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()

ELEVENLABS_API_BASE = "https://api.elevenlabs.io/v1"

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".html", ".epub"}
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20MB


def get_client() -> httpx.AsyncClient:
    """Get configured HTTP client."""
    if not settings.elevenlabs_api_key:
        raise ValueError("ELEVENLABS_API_KEY is required")

    return httpx.AsyncClient(
        headers={"xi-api-key": settings.elevenlabs_api_key},
        timeout=60.0,
    )


async def upload_document(
    file_path: Path,
    name: str | None = None,
    folder_id: str | None = None,
) -> dict[str, Any]:
    """Upload a document to the knowledge base.

    Args:
        file_path: Path to the file to upload
        name: Optional custom name (defaults to filename)
        folder_id: Optional folder ID to place the document in

    Returns:
        API response with document ID

    Raises:
        ValueError: If file type is not supported or file is too large
        httpx.HTTPStatusError: If the API request fails
    """
    if not file_path.exists():
        raise ValueError(f"File not found: {file_path}")

    if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type: {file_path.suffix}. "
            f"Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
        )

    file_size = file_path.stat().st_size
    if file_size > MAX_FILE_SIZE:
        raise ValueError(f"File too large: {file_size / 1024 / 1024:.1f}MB. Max: 20MB")

    logger.info(
        "uploading_document",
        file=str(file_path),
        size_kb=file_size / 1024,
    )

    async with get_client() as client:
        # Prepare multipart form data
        files = {"file": (file_path.name, file_path.read_bytes())}
        data: dict[str, str] = {}

        if name:
            data["name"] = name
        if folder_id:
            data["parent_folder_id"] = folder_id

        response = await client.post(
            f"{ELEVENLABS_API_BASE}/convai/knowledge-base/file",
            files=files,
            data=data if data else None,
        )
        response.raise_for_status()

        result: dict[str, Any] = response.json()
        logger.info(
            "document_uploaded",
            document_id=result.get("id"),
            name=result.get("name"),
        )
        return result


async def list_documents() -> list[dict[str, Any]]:
    """List all documents in the knowledge base.

    Returns:
        List of document records
    """
    async with get_client() as client:
        response = await client.get(f"{ELEVENLABS_API_BASE}/convai/knowledge-base")
        response.raise_for_status()

        data: dict[str, Any] = response.json()
        documents: list[dict[str, Any]] = data.get("documents", [])
        return documents


async def get_document(document_id: str) -> dict[str, Any]:
    """Get a specific document.

    Args:
        document_id: The document ID

    Returns:
        Document details
    """
    async with get_client() as client:
        response = await client.get(f"{ELEVENLABS_API_BASE}/convai/knowledge-base/{document_id}")
        response.raise_for_status()

        result: dict[str, Any] = response.json()
        return result


async def delete_document(document_id: str) -> None:
    """Delete a document from the knowledge base.

    Args:
        document_id: The document ID to delete
    """
    async with get_client() as client:
        response = await client.delete(f"{ELEVENLABS_API_BASE}/convai/knowledge-base/{document_id}")
        response.raise_for_status()
        logger.info("document_deleted", document_id=document_id)


async def trigger_rag_index(
    document_id: str,
    model: str = "e5_mistral_7b_instruct",
) -> dict[str, Any]:
    """Trigger RAG indexing for a document.

    Args:
        document_id: The document ID to index
        model: Embedding model to use:
            - e5_mistral_7b_instruct (default, best quality)
            - multilingual_e5_large_instruct (for non-English content)

    Returns:
        Indexing status
    """
    async with get_client() as client:
        response = await client.post(
            f"{ELEVENLABS_API_BASE}/convai/knowledge-base/{document_id}/rag-index",
            json={"model": model},
        )
        response.raise_for_status()

        result: dict[str, Any] = response.json()
        logger.info(
            "rag_index_triggered",
            document_id=document_id,
            status=result.get("status"),
        )
        return result


async def attach_to_agent(document_id: str, agent_id: str | None = None) -> None:
    """Attach a document to an agent's knowledge base.

    Args:
        document_id: The document ID to attach
        agent_id: The agent ID (defaults to ELEVENLABS_AGENT_ID)

    Note:
        This updates the agent's knowledge base configuration to include
        the specified document. The document must already exist.

        Uses the real API shape: prompt.knowledge_base is an array of:
        [{type: "file", name: "...", id: "...", usage_mode: "auto"}]
    """
    agent_id = agent_id or settings.elevenlabs_agent_id

    if not agent_id:
        raise ValueError("Agent ID is required (set ELEVENLABS_AGENT_ID or pass --agent-id)")

    async with get_client() as client:
        # First, get the document details to get its name
        doc_response = await client.get(
            f"{ELEVENLABS_API_BASE}/convai/knowledge-base/{document_id}"
        )
        doc_response.raise_for_status()
        doc_info: dict[str, Any] = doc_response.json()
        doc_name = doc_info.get("name", document_id)

        # Get the current agent config
        response = await client.get(f"{ELEVENLABS_API_BASE}/convai/agents/{agent_id}")
        response.raise_for_status()
        agent_config: dict[str, Any] = response.json()

        # Get current knowledge base entries
        # The real API uses prompt.knowledge_base as an array of objects
        conversation_config = agent_config.get("conversation_config", {})
        agent_settings = conversation_config.get("agent", {})
        prompt_config = agent_settings.get("prompt", {})
        current_kb: list[dict[str, Any]] = prompt_config.get("knowledge_base", [])

        # Check if already attached
        current_ids = {kb.get("id") for kb in current_kb}
        if document_id in current_ids:
            logger.info("document_already_attached", document_id=document_id, agent_id=agent_id)
            return

        # Add the new document
        new_kb_entry = {
            "type": "file",
            "name": doc_name,
            "id": document_id,
            "usage_mode": "auto",
        }
        new_kb = [*current_kb, new_kb_entry]

        # Update the agent
        update_response = await client.patch(
            f"{ELEVENLABS_API_BASE}/convai/agents/{agent_id}",
            json={
                "conversation_config": {
                    "agent": {
                        "prompt": {
                            "knowledge_base": new_kb,
                        }
                    }
                }
            },
        )
        update_response.raise_for_status()

        logger.info(
            "document_attached",
            document_id=document_id,
            agent_id=agent_id,
            total_documents=len(new_kb),
        )


async def upload_folder(folder_path: Path) -> list[dict[str, Any]]:
    """Upload all supported documents from a folder.

    Args:
        folder_path: Path to the folder

    Returns:
        List of upload results
    """
    if not folder_path.is_dir():
        raise ValueError(f"Not a directory: {folder_path}")

    results = []
    for file_path in folder_path.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in SUPPORTED_EXTENSIONS:
            try:
                result = await upload_document(file_path)
                results.append({"file": str(file_path), "result": result, "success": True})
            except Exception as e:
                logger.error("upload_failed", file=str(file_path), error=str(e))
                results.append({"file": str(file_path), "error": str(e), "success": False})

    return results


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Manage ElevenLabs Knowledge Base",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Upload command
    upload_parser = subparsers.add_parser("upload", help="Upload a document")
    upload_parser.add_argument("file", type=Path, help="File to upload")
    upload_parser.add_argument("--name", help="Custom document name")
    upload_parser.add_argument("--folder-id", help="Parent folder ID")
    upload_parser.add_argument(
        "--index", action="store_true", help="Trigger RAG indexing after upload"
    )
    upload_parser.add_argument("--attach", action="store_true", help="Attach to agent after upload")

    # Upload folder command
    upload_folder_parser = subparsers.add_parser(
        "upload-folder", help="Upload all documents from a folder"
    )
    upload_folder_parser.add_argument("folder", type=Path, help="Folder containing documents")
    upload_folder_parser.add_argument(
        "--index", action="store_true", help="Trigger RAG indexing after upload"
    )
    upload_folder_parser.add_argument(
        "--attach", action="store_true", help="Attach to agent after upload"
    )

    # List command
    subparsers.add_parser("list", help="List all documents")

    # Get command
    get_parser = subparsers.add_parser("get", help="Get document details")
    get_parser.add_argument("document_id", help="Document ID")

    # Delete command
    delete_parser = subparsers.add_parser("delete", help="Delete a document")
    delete_parser.add_argument("document_id", help="Document ID")

    # Index command
    index_parser = subparsers.add_parser("index", help="Trigger RAG indexing")
    index_parser.add_argument("document_id", help="Document ID")
    index_parser.add_argument(
        "--model",
        default="e5_mistral_7b_instruct",
        choices=["e5_mistral_7b_instruct", "multilingual_e5_large_instruct"],
        help="Embedding model",
    )

    # Attach command
    attach_parser = subparsers.add_parser("attach", help="Attach document to agent")
    attach_parser.add_argument("document_id", help="Document ID")
    attach_parser.add_argument("--agent-id", help="Agent ID (default: ELEVENLABS_AGENT_ID)")

    return parser.parse_args()


async def main() -> int:
    """Main entry point."""
    args = parse_args()

    if not args.command:
        print("Usage: python -m agent.knowledge_base <command> [options]")
        print("Commands: upload, upload-folder, list, get, delete, index, attach")
        return 1

    try:
        if args.command == "upload":
            result = await upload_document(args.file, args.name, args.folder_id)
            doc_id = result.get("id")
            print(f"✓ Uploaded: {result.get('name')} (ID: {doc_id})")

            if args.index and doc_id:
                index_result = await trigger_rag_index(doc_id)
                print(f"  RAG indexing status: {index_result.get('status')}")

            if args.attach and doc_id:
                await attach_to_agent(doc_id)
                print(f"  Attached to agent: {settings.elevenlabs_agent_id}")

        elif args.command == "upload-folder":
            results = await upload_folder(args.folder)
            success_count = sum(1 for r in results if r["success"])
            print(f"\n✓ Uploaded {success_count}/{len(results)} documents")

            for r in results:
                if r["success"]:
                    doc_id = r["result"].get("id")
                    print(f"  ✓ {r['file']} -> {doc_id}")

                    if args.index and doc_id:
                        index_result = await trigger_rag_index(doc_id)
                        print(f"    RAG: {index_result.get('status')}")

                    if args.attach and doc_id:
                        await attach_to_agent(doc_id)
                        print("    Attached to agent")
                else:
                    print(f"  ✗ {r['file']}: {r['error']}")

        elif args.command == "list":
            documents = await list_documents()
            if not documents:
                print("No documents in knowledge base.")
            else:
                print(f"{'ID':<30} {'Name':<40} {'Type':<10}")
                print("-" * 80)
                for doc in documents:
                    print(
                        f"{doc.get('id', 'N/A'):<30} "
                        f"{doc.get('name', 'N/A'):<40} "
                        f"{doc.get('type', 'N/A'):<10}"
                    )

        elif args.command == "get":
            doc = await get_document(args.document_id)
            print(f"ID: {doc.get('id')}")
            print(f"Name: {doc.get('name')}")
            print(f"Type: {doc.get('type')}")
            print(f"Status: {doc.get('status')}")
            print(f"RAG Index: {doc.get('rag_index_status', 'Not indexed')}")

        elif args.command == "delete":
            await delete_document(args.document_id)
            print(f"✓ Deleted: {args.document_id}")

        elif args.command == "index":
            result = await trigger_rag_index(args.document_id, args.model)
            print("✓ RAG indexing triggered")
            print(f"  Status: {result.get('status')}")
            print(f"  Model: {args.model}")

        elif args.command == "attach":
            await attach_to_agent(args.document_id, args.agent_id)
            print("✓ Document attached to agent")

        return 0

    except httpx.HTTPStatusError as e:
        print(f"✗ API Error ({e.response.status_code}): {e.response.text}")
        return 1
    except ValueError as e:
        print(f"✗ Error: {e}")
        return 1
    except Exception as e:
        logger.exception("unexpected_error")
        print(f"✗ Error: {e}")
        return 1


if __name__ == "__main__":
    import asyncio

    sys.exit(asyncio.run(main()))
