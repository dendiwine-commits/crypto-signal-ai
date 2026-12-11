
import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timezone

st.set_page_config(
    page_title="CRYPTO SIGNAL AI",
    page_icon="📊",
    layout="wide"
)

PAIRS = {
    "BTC/USD": "XBTUSD",
    "ETH/USD": "ETHUSD",
    "SOL/USD": "SOLUSD",
    "XRP/USD": "XRPUSD",
    "DOGE/USD": "DOGEUSD"
}

API_URL = "https://api.kraken.com/0/public/OHLC"


@st.cache_data(ttl=20)
def get_candles(pair, interval):
    response = requests.get(
        API_URL,
        params={"pair": pair, "interval": interval},
        timeout=15
    )
    response.raise_for_status()
    data = response.json()

    if data.get("error"):
        raise ValueError(", ".join(data["error"]))

    result = data["result"]
    key = next(k for k in result if k != "last")
    rows = result[key]

    df = pd.DataFrame(rows, columns=[
        "time", "open", "high", "low",
        "close", "vwap", "volume", "count"
    ])

    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["time"] = pd.to_datetime(
        df["time"], unit="s", utc=True
    )

    # Последняя свеча может быть ещё не закрыта
    df = df.iloc[:-1].copy()

    return df.dropna().reset_index(drop=True)


def indicators(df):
    df = df.copy()

    df["ema9"] = df["close"].ewm(
        span=9, adjust=False
    ).mean()

    df["ema21"] = df["close"].ewm(
        span=21, adjust=False
    ).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, 0.00000001)
    df["rsi"] = 100 - (100 / (1 + rs))

    ema12 = df["close"].ewm(
        span=12, adjust=False
    ).mean()

    ema26 = df["close"].ewm(
        span=26, adjust=False
    ).mean()

    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    df["macd_hist"] = macd - signal

    previous_close = df["close"].shift(1)

    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - previous_close).abs(),
        (df["low"] - previous_close).abs()
    ], axis=1).max(axis=1)

    df["atr"] = tr.ewm(
        alpha=1/14, adjust=False
    ).mean()

    df["volume_avg"] = df["volume"].rolling(20).mean()

    return df


def analyze(pair):
    data = {}

    for interval in [1, 5, 15]:
        candles = get_candles(pair, interval)

        if len(candles) < 40:
            raise ValueError(
                f"Недостаточно свечей M{interval}"
            )

        data[interval] = indicators(candles)

    m1 = data[1].iloc[-1]
    m5 = data[5].iloc[-1]
    m15 = data[15].iloc[-1]

    long_checks = [
        m15["ema9"] > m15["ema21"],
        m5["ema9"] > m5["ema21"],
        m1["close"] > m1["ema9"],
        50 <= m1["rsi"] <= 70,
        m1["macd_hist"] > 0
    ]

    short_checks = [
        m15["ema9"] < m15["ema21"],
        m5["ema9"] < m5["ema21"],
        m1["close"] < m1["ema9"],
        30 <= m1["rsi"] <= 50,
        m1["macd_hist"] < 0
    ]

    long_score = sum(long_checks)
    short_score = sum(short_checks)

    signal = "ПРОПУСТИТЬ"
    entry = float(m1["close"])
    stop = None
    target = None

    atr = float(m1["atr"])

    if long_score >= 4 and long_score - short_score >= 2:
        signal = "LONG"
        stop = entry - atr * 1.2
        target = entry + atr * 1.8

    elif short_score >= 4 and short_score - long_score >= 2:
        signal = "SHORT"
        stop = entry + atr * 1.2
        target = entry - atr * 1.8

    return {
        "signal": signal,
        "entry": entry,
        "stop": stop,
        "target": target,
        "rsi": float(m1["rsi"]),
        "atr": atr,
        "long_score": long_score,
        "short_score": short_score,
        "time": m1["time"]
    }


st.title("📊 CRYPTO SIGNAL AI")
st.caption("Мобильный анализатор рынка · Kraken · M1 / M5 / M15")

st.info(
    "Первая тестовая версия. Сигналы основаны на технических "
    "условиях и не являются гарантией движения цены. "
    "Реальные сделки и автоматическое исполнение отключены."
)

if "journal" not in st.session_state:
    st.session_state.journal = []

col1, col2 = st.columns(2)

with col1:
    st.metric("Инструменты", "5")

with col2:
    st.metric("Режим", "Демо-анализ")

if st.button("🔄 ОБНОВИТЬ АНАЛИЗ", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

st.subheader("Результаты анализа")

results = []

for symbol, pair in PAIRS.items():
    with st.container(border=True):
        st.markdown(f"### {symbol}")

        try:
            result = analyze(pair)
            results.append({
                "Инструмент": symbol,
                "Сигнал": result["signal"],
                "LONG": f'{result["long_score"]}/5',
                "SHORT": f'{result["short_score"]}/5',
                "RSI": round(result["rsi"], 1),
                "Вход": result["entry"],
                "Время": result["time"].strftime("%H:%M UTC")
            })

            if result["signal"] == "LONG":
                st.success("🟢 LONG — условия в пользу роста")

            elif result["signal"] == "SHORT":
                st.error("🔴 SHORT — условия в пользу снижения")

            else:
                st.warning("🟡 ПРОПУСТИТЬ — недостаточно совпадений")

            a, b, c = st.columns(3)

            a.metric("Цена закрытия M1", f'{result["entry"]:.6g}')
            b.metric("RSI", f'{result["rsi"]:.1f}')
            c.metric(
                "Совпадение",
                f'{max(result["long_score"], result["short_score"])}/5'
            )

            if result["stop"] is not None:
                st.write(f'**Stop Loss:** {result["stop"]:.6g}')
                st.write(f'**Take Profit:** {result["target"]:.6g}')

            st.caption(
                "Расчётные уровни по ATR, не гарантия достижения."
            )

            if st.button(
                "📝 Записать сигнал в журнал",
                key=f"save_{symbol}"
            ):
                st.session_state.journal.append({
                    "Инструмент": symbol,
                    "Сигнал": result["signal"],
                    "Цена": result["entry"],
                    "Время UTC": result["time"].strftime(
                        "%Y-%m-%d %H:%M"
                    )
                })
                st.success("Записано в журнал!")

        except Exception as error:
            st.error(f"Не удалось получить данные: {error}")


if results:
    st.subheader("Общая таблица")
    st.dataframe(
        pd.DataFrame(results),
        use_container_width=True,
        hide_index=True
    )

st.divider()
st.subheader("📒 Журнал сигналов")

if st.session_state.journal:
    st.dataframe(
        pd.DataFrame(st.session_state.journal),
        use_container_width=True,
        hide_index=True
    )

    if st.button("Очистить журнал"):
        st.session_state.journal = []
        st.rerun()
else:
    st.caption("Пока нет записанных сигналов.")

st.divider()
st.caption(
    "Данные: публичный API Kraken. Обновление выполняется "
    "по нажатию кнопки или при перезагрузке страницы. "
    "OTC-котировки PO TRADE могут отличаться от Kraken."
)

st.caption(
    "Совпадение 4/5 — количество выполненных условий, "
    "а не вероятность успешной сделки."
)
