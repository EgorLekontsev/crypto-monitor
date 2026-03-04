from fastapi import FastAPI, Request, Depends, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from sqlalchemy import Integer, String, Float, DateTime, select, func
from sqlalchemy.orm import declarative_base, Mapped, mapped_column
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy import Enum as SQLEnum

from datetime import datetime, timedelta
import asyncio
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
import httpx
import os
from dotenv import load_dotenv
from enum import Enum

load_dotenv()

CG_API_KEY = os.getenv("CG_API_KEY")
if not CG_API_KEY:
    raise ValueError("CG_API_KEY не найден в .env")


DATABASE_URL = "sqlite+aiosqlite:///prices.db"
engine = create_async_engine(DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

Base = declarative_base()

class AssetType(str, Enum):
    crypto = "crypto"
    fiat = "fiat"

class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[AssetType] = mapped_column(
        SQLEnum(
            AssetType,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            native_enum=False,
        ),
        nullable=False
    )
    symbol: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String)
    coingecko_id: Mapped[str | None] = mapped_column(String, nullable=True)
    last_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    change_24h: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_updated: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

class PriceHistory(Base):
    __tablename__ = "price_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(Integer)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    price_rub: Mapped[float] = mapped_column(Float)

app = FastAPI(title="Мониторинг RUB — простой вариант")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

async def get_db():
    async with SessionLocal() as session:
        yield session

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        count = (await db.execute(select(func.count()).select_from(Asset))).scalar_one()
        if count == 0:
            initial_assets = [
                Asset(type=AssetType.crypto, symbol="BTC", name="Bitcoin", coingecko_id="bitcoin"),
                Asset(type=AssetType.crypto, symbol="ETH", name="Ethereum", coingecko_id="ethereum"),
                Asset(type=AssetType.crypto, symbol="SOL", name="Solana", coingecko_id="solana"),
                Asset(type=AssetType.fiat, symbol="USD", name="Доллар США"),
                Asset(type=AssetType.fiat, symbol="EUR", name="Евро"),
                Asset(type=AssetType.fiat, symbol="CNY", name="Юань"),
                Asset(type=AssetType.fiat, symbol="TRY", name="Турецкая лира"),
                Asset(type=AssetType.fiat, symbol="KZT", name="Тенге"),
            ]
            db.add_all(initial_assets)
            await db.commit()
            print("Добавлены начальные активы")

async def update_prices():
    async with SessionLocal() as db:
        assets_result = await db.execute(select(Asset))
        assets = assets_result.scalars().all()

        # Крипта — CoinGecko
        crypto_assets = [a for a in assets if a.type == AssetType.crypto and a.coingecko_id]
        if crypto_assets:
            ids = ",".join(a.coingecko_id for a in crypto_assets)
            url = (
                f"https://api.coingecko.com/api/v3/simple/price"
                f"?ids={ids}&vs_currencies=rub&include_24hr_change=true"
                f"&x_cg_demo_api_key={CG_API_KEY}"
            )
            async with httpx.AsyncClient() as client:
                try:
                    r = await client.get(url, timeout=10.0)
                    r.raise_for_status()
                    data = r.json()
                    now = datetime.utcnow()
                    for asset in crypto_assets:
                        coin_data = data.get(asset.coingecko_id, {})
                        if coin_data:
                            price = coin_data.get("rub")
                            change = coin_data.get("rub_24h_change")
                            asset.last_price = price
                            asset.change_24h = change
                            asset.last_updated = now
                            hist = PriceHistory(asset_id=asset.id, price_rub=price)
                            db.add(hist)
                except Exception as e:
                    print(f"Ошибка CoinGecko: {e}")

        # Фиат — ЦБ РФ
        fiat_assets = [a for a in assets if a.type == AssetType.fiat]
        if fiat_assets:
            async with httpx.AsyncClient() as client:
                try:
                    r = await client.get("https://www.cbr-xml-daily.ru/daily_json.js", timeout=8.0)
                    r.raise_for_status()
                    data = r.json()
                    valute = data.get("Valute", {})
                    now = datetime.utcnow()
                    for asset in fiat_assets:
                        code = asset.symbol.upper()
                        if code in valute:
                            info = valute[code]
                            price = info["Value"] / info["Nominal"]
                            prev = info.get("Previous", price)
                            change_pct = ((price - prev) / prev * 100) if prev != 0 else 0.0
                            asset.last_price = price
                            asset.change_24h = change_pct
                            asset.last_updated = now
                            hist = PriceHistory(asset_id=asset.id, price_rub=price)
                            db.add(hist)
                except Exception as e:
                    print(f"Ошибка ЦБ РФ: {e}")

        await db.commit()
        print(f"Обновление цен выполнено: {datetime.now().strftime('%H:%M:%S')}")

@app.on_event("startup")
async def startup_event():
    await init_db()
    scheduler = AsyncIOScheduler()
    scheduler.add_job(update_prices, IntervalTrigger(minutes=10))
    scheduler.start()
    asyncio.create_task(update_prices())

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/api/assets")
async def get_assets(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Asset).order_by(Asset.type, Asset.symbol)
    )
    assets = result.scalars().all()
    return [
        {
            "id": a.id,
            "symbol": a.symbol,
            "name": a.name,
            "type": a.type.value,
            "last_price": round(a.last_price, 2) if a.last_price is not None else None,
            "change_24h": round(a.change_24h, 2) if a.change_24h is not None else None,
            "last_updated": a.last_updated.isoformat() if a.last_updated else None,
        }
        for a in assets
    ]

@app.get("/api/history/{asset_id}")
async def get_history(
    asset_id: int,
    db: AsyncSession = Depends(get_db)
):

    now = datetime.utcnow()
    since = now - timedelta(hours=1)

    result = await db.execute(
        select(PriceHistory)
        .where(PriceHistory.asset_id == asset_id)
        .where(PriceHistory.timestamp >= since)
        .order_by(PriceHistory.timestamp.asc())
    )

    history = result.scalars().all()

    # print(f"[DEBUG] 1h | Актив {asset_id} | Точек: {len(history)} | from {since} to {now}")

    return [
        {
            "timestamp": h.timestamp.isoformat(),
            "price_rub": round(h.price_rub, 2),
        }
        for h in history
    ]

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)