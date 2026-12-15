import os
import time
import asyncio
import aiohttp

from dotenv import load_dotenv

load_dotenv()


class SyncPay:
    BASE_URL = "https://api.syncpayments.com.br/api/partner/v1"

    def __init__(self):
        self.client_id = os.getenv("SYNCPAY_CLIENT_ID")
        self.client_secret = os.getenv("SYNCPAY_CLIENT_SECRET")
        self.token = None
        self.expires_at = 0
        self.lock = asyncio.Lock()

    async def authenticate(self):
        async with self.lock:
            if self.token and time.monotonic() < self.expires_at:
                return self.token

            if not self.client_id or not self.client_secret:
                raise RuntimeError("Credenciais SyncPay ausentes.")

            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=20)
            ) as session:

                async with session.post(
                    f"{self.BASE_URL}/auth-token",
                    json={
                        "client_id": self.client_id,
                        "client_secret": self.client_secret
                    },
                    allow_redirects=False
                ) as response:

                    if response.status != 200:
                        raise RuntimeError(
                            f"Falha na autenticação: HTTP {response.status}"
                        )

                    data = await response.json()

                    self.token = data["access_token"]
                    self.expires_at = (
                        time.monotonic()
                        + int(data["expires_in"]) - 60
                    )

                    return self.token

    async def create_pix(self, amount_cents, description):
        if not isinstance(amount_cents, int) or amount_cents <= 0:
            raise ValueError("Valor inválido.")

        token = await self.authenticate()

        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=30)
        ) as session:

            async with session.post(
                f"{self.BASE_URL}/cash-in",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json"
                },
                json={
                    "amount": amount_cents / 100,
                    "description": description
                },
                allow_redirects=False
            ) as response:

                if response.status not in (200, 201):
                    raise RuntimeError(
                        f"Erro ao gerar PIX: HTTP {response.status}"
                    )

                return await response.json()

    async def get_transaction(self, identifier):
        from uuid import UUID

        identifier = str(UUID(identifier))
        token = await self.authenticate()

        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20)
        ) as session:

            async with session.get(
                f"{self.BASE_URL}/transaction/{identifier}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json"
                },
                allow_redirects=False
            ) as response:

                if response.status != 200:
                    raise RuntimeError(
                        f"Erro na consulta: HTTP {response.status}"
                    )

                return await response.json()

    async def verify_payment(self, identifier, expected_cents):
        from decimal import Decimal

        response = await self.get_transaction(identifier)
        data = response["data"]

        if str(data["reference_id"]) != str(identifier):
            raise RuntimeError("Identificador divergente.")

        if data["currency"] != "BRL":
            raise RuntimeError("Moeda inválida.")

        expected = Decimal(expected_cents) / Decimal(100)
        received = Decimal(str(data["amount"]))

        if received != expected:
            raise RuntimeError("Valor da transação divergente.")

        status = data["status"]

        return {
            "identifier": identifier,
            "status": status,
            "amount_cents": expected_cents,
            "paid": status == "completed"
        }

    async def get_balance(self):
        token = await self.authenticate()

        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20)
        ) as session:

            async with session.get(
                f"{self.BASE_URL}/balance",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json"
                },
                allow_redirects=False
            ) as response:

                if response.status != 200:
                    raise RuntimeError(
                        f"Erro ao consultar saldo: HTTP {response.status}"
                    )

                return await response.json()


async def test_connection():
    gateway = SyncPay()

    try:
        await gateway.authenticate()
        print("[OK] Autenticação SyncPay realizada.")

        await gateway.get_balance()
        print("[OK] Consulta de saldo realizada.")

    except Exception as error:
        print(f"[ERRO] {error}")


if __name__ == "__main__":
    asyncio.run(test_connection())
