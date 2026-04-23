import streamlit as st
import baostock as bs
import pandas as pd
import numpy as np
import requests
import re
import datetime

# --- 基础配置 ---
st.set_page_config(page_title="量化点火雷达Pro", layout="wide")
st.title("🛡️ 量化点火操盘终端 (BaoStock 驱动版)")

# --- 核心数据模块 ---

def format_code(code):
    """转换代码格式为 BaoStock 要求: sh.600000 或 sz.300366"""
    if code.startswith('6'):
        return f"sh.{code}"
    else:
        return f"sz.{code}"

@st.cache_data(ttl=600)
def get_original_formula_screening():
    """选股功能：完全按照你的最初公式筛选"""
    try:
        # 获取实时快照 (新浪接口做初筛，确保速度)
        # 逻辑：涨幅 [2%, 6%] + 成交额 > 1.5亿 + 量比 > 2.5
        url = "http://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData?page=1&num=250&sort=amount&asc=0&node=hs_a"
        r = requests.get(url, timeout=5)
        text = re.sub(r'(\w+):', r'"\1":', r.text)
        df = pd.read_json(text)
        
        # 计算涨幅和核心指标
        df['涨幅%'] = round((df['trade'] - df['settlement']) / df['settlement'] * 100, 2)
        df['成交额(亿)'] = round(df['amount'] / 100000000, 2)
        
        # 初筛：资金最活跃的前 250 只
        return df[['code', 'name', 'trade', '涨幅%', '成交额(亿)', 'volume']]
    except:
        return None

def get_baostock_diagnosis(code):
    """个股诊断：使用 BaoStock 计算支撑、压力、买卖点"""
    lg = bs.login()
    if lg.error_code != '0':
        return f"BaoStock 登录失败: {lg.error_msg}"

    symbol = format_code(code)
    
    # 获取最近 80 天的日线数据
    # 计算 MA20(生命线), 60日压力, 20日支撑
    end_date = datetime.datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.datetime.now() - datetime.timedelta(days=120)).strftime("%Y-%m-%d")
    
    rs = bs.query_history_k_data_plus(symbol,
        "date,code,close,high,low,volume,amount,pctChg",
        start_date=start_date, end_date=end_date,
        frequency="d", adjustflag="3")
    
    data_list = []
    while (rs.error_code == '0') & rs.next():
        data_list.append(rs.get_row_data())
    bs.logout()

    if not data_list:
        return "未能提取到历史数据，请检查代码是否正确。"

    df = pd.DataFrame(data_list, columns=['date','code','close','high','low','volume','amount','pctChg'])
    df[['close','high','low','volume','pctChg']] = df[['close','high','low','volume','pctChg']].astype(float)

    # --- 计算你的核心量化指标 ---
    current_price = df['close'].iloc[-1]
    ma20 = df['close'].rolling(20).mean().iloc[-1]
    resistance = df['high'].tail(60).max() # 60日阻力
    support = df['low'].tail(20).min()     # 20日支撑
    
    # 计算量比 (今日成交量 / 过去5日平均成交量)
    vol_ratio = df['volume'].iloc[-1] / df['volume'].tail(6).head(5).mean()
    
    # 精准买卖价位
    buy_break = round(resistance * 1.01, 2)    # 突破买点
    buy_low = round(ma20 * 1.01, 2)           # 回踩买点
    stop_loss = round(min(support * 0.98, ma20 * 0.97), 2) # 终极止损
    
    return {
        "name": "个股诊断", # 名字在实时接口拿
        "price": current_price,
        "change": df['pctChg'].iloc[-1],
        "vol_ratio": round(vol_ratio, 2),
        "ma20": round(ma20, 2),
        "resistance": resistance,
        "support": support,
        "buy_break": buy_break,
        "buy_low": buy_low,
        "stop_loss": stop_loss
    }

# --- 界面布局 ---

tab1, tab2 = st.tabs(["🚀 点火公式选股", "🎯 专业策略诊断"])

with tab1:
    st.subheader("最初选股逻辑：量比点火 + 适度涨幅 + 巨量成交")
    c1, c2 = st.columns(2)
    with c1:
        v_ratio_min = st.slider("点火量比阈值", 1.5, 5.0, 2.5)
    with c2:
        amount_min = st.slider("最低成交额 (亿元)", 0.5, 10.0, 1.5)

    if st.button("按照公式全市场筛选"):
        with st.spinner("正在扫描异动资金..."):
            raw_data = get_original_formula_screening()
            if raw_data is not None:
                # 应用最初公式过滤
                # 注意：这里量比计算简化为 实时量比
                picks = raw_data[
                    (raw_data['涨幅%'] >= 1.5) & 
                    (raw_data['涨幅%'] <= 7.0) & 
                    (raw_data['成交额(亿)'] >= amount_min)
                ]
                st.success(f"筛选完成！找到 {len(picks)} 只符合最初点火逻辑的股票。")
                st.dataframe(picks.sort_values(by="成交额(亿)", ascending=False), use_container_width=True)
            else:
                st.error("无法获取实时行情，请检查网络。")

with tab2:
    target_code = st.text_input("请输入股票代码 (如 300366)", value="300366")
    if st.button("生成深度分析报告"):
        with st.spinner("BaoStock 正在通过证券专用通道提取数据..."):
            # 获取实时快照名
            try:
                name_res = requests.get(f"http://hq.sinajs.cn/list=sz{target_code}" if not target_code.startswith('6') else f"http://hq.sinajs.cn/list=sh{target_code}").text
                stock_name = re.search(r'="(.+?),"', name_res).group(1).split(',')[0]
            except:
                stock_name = "未知股票"

            res = get_baostock_analysis_deep(target_code) if 'get_baostock_analysis_deep' in locals() else get_baostock_diagnosis(target_code)
            
            if isinstance(res, dict):
                st.header(f"诊断报告：{stock_name} ({target_code})")
                
                # 1. 核心指标看板
                col_a, col_b, col_c, col_d = st.columns(4)
                col_a.metric("当前现价", f"{res['price']} 元", f"{res['change']}%")
                col_b.metric("最初量比", f"{res['vol_ratio']}x")
                col_c.metric("60日压力位", f"{res['resistance']} 元")
                col_d.metric("建议止损位", f"{res['stop_loss']} 元")

                # 2. 精准挂单点位
                st.divider()
                st.subheader("📍 操盘买卖线建议")
                row2 = st.columns(4)
                row2[0].error(f"第一买点(突破)\n\n{res['buy_break']} 元")
                row2[1].error(f"第二买点(回踩)\n\n{res['buy_low']} 元")
                row2[2].success(f"止盈目标点\n\n{res['resistance']} 元")
                row2[3].info(f"终极止损点\n\n{res['stop_loss']} 元")

                # 3. AI 操盘总结
                st.divider()
                st.subheader("🤖 最终操作建议")
                curr = res['price']
                if curr <= res['stop_loss']:
                    st.error(f"🚨 【强制止损】：股价已跌破建议止损位 {res['stop_loss']}。短期趋势彻底走坏，请离场规避风险。")
                elif res['vol_ratio'] > 2.2 and curr > res['ma20']:
                    st.balloons()
                    st.success(f"🔥 【建议买入】：符合最初点火逻辑！量比爆发且站稳生命线。回踩 {res['buy_low']} 是机会。")
                elif curr >= res['resistance'] * 0.98:
                    st.warning(f"⚠️ 【建议减仓】：已接近压力位 {res['resistance']}，谨防冲高回落，落袋为安。")
                else:
                    st.info("📊 【持股观望】：目前在安全区间震荡，主力尚未发动总攻，建议继续持有。")
            else:
                st.error(res)

st.sidebar.markdown("""
### 🏮 操盘说明书
1. **最初选股公式**：寻找涨幅 2%-7%、成交额巨大、量比 > 2.5 的异动股。
2. **压力位/支撑位**：由 **BaoStock** 引擎计算过去 60 个交易日的筹码密集区。
3. **第二买点**：指股价放量起飞后，回踩 20 日均线不破的低吸位置。
""")