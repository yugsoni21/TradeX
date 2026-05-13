"""Configuration validation with Pydantic."""

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
except ImportError:
    BaseSettings = None
    SettingsConfigDict = None


class FillModelConfig(BaseModel):
    """Simulation fill model parameters."""

    market_slippage_atr_fraction: float = Field(0.1, ge=0, le=1)
    spread_fraction: float = Field(0.5, ge=0, le=1)
    commission_per_share: float = Field(0.001, ge=0)
    limit_fill_probability_base: float = Field(0.7, ge=0, le=1)


class RiskConfig(BaseModel):
    """Risk control parameters."""

    max_position_pct: float = Field(0.1, ge=0, le=1)
    max_total_exposure_pct: float = Field(0.5, ge=0, le=1)
    max_positions: int = Field(5, ge=1, le=100)
    max_daily_loss_pct: float = Field(0.02, ge=0, le=1)
    max_daily_loss_abs: float = Field(500, ge=0)
    cooldown_after_losses: int = Field(3, ge=0, le=20)
    vol_spike_multiplier: float = Field(2.0, ge=1, le=5)
    max_spread_bps: float = Field(50, ge=1, le=1000)
    max_drawdown_pct: float = Field(0.10, ge=0, le=1)
    use_atr_sizing: bool = Field(True, description="Scale position by ATR for volatility adjustment")


class StrategyParams(BaseModel):
    """Strategy parameters - extensible."""

    model_config = {"extra": "allow"}


class StrategyConfig(BaseModel):
    """Strategy configuration."""

    name: str
    params: StrategyParams = Field(default_factory=StrategyParams)


class ScheduleConfig(BaseModel):
    """Schedule for live/paper runs."""

    interval_minutes: int = Field(1, ge=1, le=60)
    timezone: str = "America/Toronto"
    market_hours_only: bool = True
    pre_market: bool = False
    post_market: bool = False


class DataConfig(BaseModel):
    """Data provider configuration."""

    provider: str = "yahoo"
    lookback_days: int = Field(30, ge=1, le=365)
    interval: str = Field("1D", description="1D | 5m | 1m")
    symbols_per_tick: int | None = Field(None, description="Max symbols per tick when using broad universe (rotates)")
    filter_by_open_markets: bool = Field(True, description="Only trade symbols from exchanges currently open (US, TSX, crypto)")


class WalkForwardConfig(BaseModel):
    """Walk-forward evaluation config."""

    enabled: bool = False
    train_days: int = 252
    test_days: int = 63


class AppConfig(BaseModel):
    """Main application configuration from YAML."""

    mode: str = Field(..., pattern="^(backtest|paper|live)$")
    broker: str = "alpaca"
    start_date: str | None = None
    end_date: str | None = None
    symbols: list[str] = Field(default_factory=list)
    symbols_file: str | None = Field(None, description="Load symbols from file (overrides symbols if set)")
    symbols_files: list[str] | None = Field(None, description="Load from multiple files (US, CA, etc.); merges and dedupes")
    strategy: StrategyConfig
    fill_model: FillModelConfig = Field(default_factory=FillModelConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    schedule: ScheduleConfig | None = None
    data: DataConfig = Field(default_factory=DataConfig)
    walk_forward: WalkForwardConfig = Field(default_factory=WalkForwardConfig)
    ibkr: dict[str, Any] | None = None
    use_broker_api: bool = False
    initial_cash: float = Field(100_000.0, ge=1, le=1e9, description="Starting capital for simulation")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "AppConfig":
        """Load config from YAML file."""
        path = Path(path)
        with open(path) as f:
            data = yaml.safe_load(f)
        obj = cls.model_validate(data)
        from src.data.symbols import is_blocked
        all_symbols: list[str] = []
        multi = getattr(obj, "symbols_files", None) or (data.get("symbols_files") if isinstance(data, dict) else None)
        if multi:
            for sf in multi:
                fp = Path(sf) if Path(sf).is_absolute() else path.parent.parent / sf
                if fp.exists():
                    syms = [ln.strip() for ln in fp.read_text().splitlines() if ln.strip() and not ln.strip().startswith("#")]
                    all_symbols.extend(s for s in syms if not is_blocked(s))
            if all_symbols:
                seen = set()
                obj.symbols = [s for s in all_symbols if s not in seen and not seen.add(s)]
        else:
            sf = getattr(obj, "symbols_file", None) or (data.get("symbols_file") if isinstance(data, dict) else None)
            if sf:
                filepath = Path(sf) if Path(sf).is_absolute() else path.parent.parent / sf
                if filepath.exists():
                    symbols = [ln.strip() for ln in filepath.read_text().splitlines() if ln.strip() and not ln.strip().startswith("#")]
                    obj.symbols = [s for s in symbols if not is_blocked(s)]
        return obj


def _env_path() -> str:
    p = Path(__file__).resolve().parent.parent / ".env"
    return str(p)


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(_env_path())
    except ImportError:
        pass


if BaseSettings is not None and SettingsConfigDict is not None:

    class EnvSettings(BaseSettings):
        """Environment variables for secrets and runtime."""

        model_config = SettingsConfigDict(
            env_file=_env_path(),
            env_file_encoding="utf-8",
            extra="ignore",
        )

        database_url: str = "sqlite:///./data/trading.db"
        alpaca_api_key: str = ""
        alpaca_secret_key: str = ""
        alpaca_base_url: str = "https://paper-api.alpaca.markets"
        polygon_api_key: str = ""
        newsapi_key: str = ""
        redis_url: str = ""
        broker: str = "alpaca"
        ibkr_host: str = "127.0.0.1"
        ibkr_port: int = 7497
        ibkr_client_id: int = 1
        trading_halt: int = 0
        telegram_bot_token: str = ""
        telegram_chat_id: str = ""
        discord_webhook_url: str = ""
        tz: str = "America/Toronto"

else:

    class EnvSettings:
        """Environment variables - fallback when pydantic_settings not installed."""

        def __init__(self) -> None:
            _load_dotenv()
            self.database_url = os.getenv("DATABASE_URL", "sqlite:///./data/trading.db")
            self.alpaca_api_key = os.getenv("ALPACA_API_KEY", "")
            self.alpaca_secret_key = os.getenv("ALPACA_SECRET_KEY", "")
            self.alpaca_base_url = os.getenv("ALPACA_BASE_URL", "https://paper-api.alpaca.markets")
            self.polygon_api_key = os.getenv("POLYGON_API_KEY", "")
            self.newsapi_key = os.getenv("NEWSAPI_KEY", "")
            self.redis_url = os.getenv("REDIS_URL", "")
            self.broker = os.getenv("BROKER", "alpaca")
            self.ibkr_host = os.getenv("IBKR_HOST", "127.0.0.1")
            self.ibkr_port = int(os.getenv("IBKR_PORT", "7497"))
            self.ibkr_client_id = int(os.getenv("IBKR_CLIENT_ID", "1"))
            self.trading_halt = int(os.getenv("TRADING_HALT", "0"))
            self.telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
            self.telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
            self.discord_webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "")
            self.tz = os.getenv("TZ", "America/Toronto")
