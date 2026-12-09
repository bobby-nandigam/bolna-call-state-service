"""Send sample deliveries to a running local service."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen
from uuid import uuid4


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    base_url = parser.parse_args().base_url.rstrip("/")

    def send(call_id: str, status: str, minute: int, event_id: str) -> None:
        event = {
            "event_id": event_id,
            "call_id": call_id,
            "status": status,
            "timestamp": f"2024-01-15T10:{minute:02d}:00Z",
            "metadata": {},
        }
        request = Request(
            f"{base_url}/webhooks/call-status",
            data=json.dumps(event).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=10) as response:
            print(f"{call_id} {status}: {json.load(response)['result']}")

    normal, reversed_call, concurrent = (f"call_{uuid4().hex}" for _ in range(3))
    for minute, status in enumerate(
        ("initiated", "ringing", "in-progress", "completed")
    ):
        send(normal, status, minute, uuid4().hex)

    completed_id = uuid4().hex
    send(reversed_call, "completed", 3, completed_id)
    send(reversed_call, "in-progress", 2, uuid4().hex)
    send(reversed_call, "completed", 3, completed_id)

    with ThreadPoolExecutor(max_workers=3) as pool:
        requests = [
            pool.submit(send, concurrent, status, minute, uuid4().hex)
            for minute, status in enumerate(("ringing", "in-progress", "completed"))
        ]
        for request in requests:
            request.result()

    for call_id in (normal, reversed_call, concurrent):
        with urlopen(f"{base_url}/calls/{call_id}", timeout=10) as response:
            print(f"Final {call_id}: {json.load(response)['status']}")


if __name__ == "__main__":
    main()
