import argparse
import itertools
import os
import time
from colorama import Fore, init
import requests

init(autoreset=True)

DEV_INFO = {
    "name": "ahmad ali king",
    "version": "1.1.0",
    "contact": "https://github.com/ahmadinejad",
}

BANNER = f"""
{Fore.RED}╔════════════════════════════════════════════════╗
{Fore.RED}║         {Fore.WHITE}REQUEST DISPATCHER & PROXY ROTATOR      {Fore.RED}║
{Fore.RED}║         {Fore.YELLOW}Multi-Proxy Support (HTTP/SOCKS)       {Fore.RED}║
{Fore.RED}╚════════════════════════════════════════════════╝
"""


def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def load_proxies(proxy_file: str | None) -> list[str]:
    if not proxy_file or not os.path.exists(proxy_file):
        return []
    proxies = []
    with open(proxy_file, "r", encoding="utf-8") as f:
        for line in f:
            p = line.strip()
            if p and not p.startswith("#"):
                proxies.append(p)
    return proxies


def format_proxy_dict(proxy_url: str | None) -> dict[str, str] | None:
    if not proxy_url:
        return None
    return {"http": proxy_url, "https": proxy_url}


def send_request(endpoint: str, target_id: str, reason: int, proxy_url: str | None, timeout: int = 10):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": f"https://www.tiktok.com/@{target_id}",
    }
    params = {
        "aid": 1988,
        "app_language": "en",
        "report_type": "user",
        "object_id": target_id,
        "reason": reason,
    }
    try:
        response = requests.post(
            endpoint,
            params=params,
            headers=headers,
            proxies=format_proxy_dict(proxy_url),
            timeout=timeout,
        )
        proxy_label = proxy_url if proxy_url else "Direct (No Proxy)"
        print(
            f"{Fore.GREEN}[+] Target: {Fore.WHITE}@{target_id} "
            f"{Fore.CYAN}| Proxy: {Fore.WHITE}{proxy_label} "
            f"{Fore.GREEN}| Status: {response.status_code}"
        )
    except requests.RequestException as exc:
        print(f"{Fore.RED}[-] Request error ({proxy_url}): {exc}")


def parse_args():
    parser = argparse.ArgumentParser(
        description="CLI tool to dispatch requests with proxy rotation and configurable pacing.",
        epilog=f"Developer: {DEV_INFO['name']} | Version: {DEV_INFO['version']}",
    )
    parser.add_argument("-u", "--username", required=True, help="Target username without @")
    parser.add_argument("-c", "--count", type=int, default=1, help="Number of requests to send (default: 1)")
    parser.add_argument("-d", "--delay", type=float, default=5.0, help="Delay in seconds between requests (default: 5)")
    parser.add_argument("-p", "--proxies", type=str, default=None, help="Path to text file containing proxy list (one per line)")
    parser.add_argument(
        "--endpoint",
        type=str,
        default="https://www.tiktok.com/api/report/",
        help="Target API endpoint URL",
    )
    parser.add_argument("--reason", type=int, default=90013, help="Reason code for the request (default: 90013)")
    return parser.parse_args()


def main():
    clear_screen()
    print(BANNER)
    args = parse_args()

    proxies = load_proxies(args.proxies)
    proxy_cycle = itertools.cycle(proxies) if proxies else None

    for i in range(args.count):
        current_proxy = next(proxy_cycle) if proxy_cycle else None
        send_request(
            endpoint=args.endpoint,
            target_id=args.username,
            reason=args.reason,
            proxy_url=current_proxy,
        )
        if i < args.count - 1 and args.delay > 0:
            time.sleep(args.delay)


if __name__ == "__main__":
    main()
