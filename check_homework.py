import streamlit as st
import pandas as pd
import re
import io
import os
import datetime
import hashlib # 用于计算文件哈希值
from pathlib import Path

# --- 页面配置 ---
st.set_page_config(page_title="高级作业管理系统", layout="wide")
st.title("🚀 高级作业提交分析系统")

# --- 配置区 ---
DEFAULT_ROSTER_PATH = "花名册.xlsx"
BASE_DIR = Path(".")

def extract_id(filename):
    """提取9位学号"""
    match = re.search(r'\d{9}', filename)
    return match.group() if match else None

def calculate_file_md5(file_path):
    """计算文件MD5哈希值"""
    hash_md5 = hashlib.md5()
    try:
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()
    except Exception:
        return None # 文件无法读取时返回None

@st.cache_data
def get_student_info(file_path):
    """自动读取学号和后一列姓名"""
    if not os.path.exists(file_path):
        return None, f"未找到文件: {file_path}"
    try:
        df = pd.read_excel(file_path)
        sid_idx = next((i for i, col in enumerate(df.columns) if '学号' in str(col)), None)
        if sid_idx is None:
            for i, col in enumerate(df.columns):
                if any(re.search(r'\d{9}', str(v)) for v in df[col].dropna().head(5)):
                    sid_idx = i
                    break
        if sid_idx is None: return None, "未找到学号列"
        
        name_idx = sid_idx + 1
        roster = {}
        for _, row in df.iterrows():
            sid_match = re.search(r'\d{9}', str(row[df.columns[sid_idx]]))
            if sid_match:
                s_id = sid_match.group()
                s_name = str(row[df.columns[name_idx]]) if name_idx < len(df.columns) else "未知"
                roster[s_id] = s_name
        return roster, None
    except Exception as e:
        return None, str(e)

# --- 业务逻辑 ---
roster_dict, err = get_student_info(DEFAULT_ROSTER_PATH)

if err:
    st.error(f"❌ 错误: {err}")
else:
    folders = sorted([d for d in BASE_DIR.iterdir() if d.is_dir() and d.name.startswith("学生作业")])
    
    if folders:
        # 1. 设置截止日期（用于迟交分析）
        with st.sidebar:
            st.header("⚙️ 任务设置")
            deadline_date = st.date_input("设置截止日期", datetime.date.today())
            deadline_time = st.time_input("设置截止时间", datetime.time(23, 59))
            deadline = datetime.datetime.combine(deadline_date, deadline_time)
            st.info(f"截止时间: {deadline.strftime('%Y-%m-%d %H:%M')}")

        selected_folder = st.selectbox("📂 选择作业批次", [f.name for f in folders])
        folder_path = BASE_DIR / selected_folder
        
        # --- 扫描文件夹核心逻辑 ---
        # 仅处理 .py 文件进行哈希计算
        files_to_process = list(folder_path.glob("*.py")) 
        all_roster_ids = set(roster_dict.keys())
        
        analysis = {
            "valid": {},    # 合规提交 {学号: [文件信息]}
            "unknown": [],  # 异常文件 (学号不在花名册)
            "duplicate": {}, # 重复提交统计
            "similarity": {} # 相似度初筛结果 {md5_hash: [文件信息]}
        }

        for f in files_to_process:
            sid = extract_id(f.name)
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(f))
            is_late = mtime > deadline
            md5_hash = calculate_file_md5(f) # 计算MD5
            
            file_info = {
                "name": f.name, 
                "time": mtime, 
                "is_late": is_late, 
                "path": f,
                "md5": md5_hash
            }

            if not sid:
                analysis["unknown"].append(file_info)
            elif sid not in all_roster_ids:
                analysis["unknown"].append(file_info)
            else:
                if sid not in analysis["valid"]:
                    analysis["valid"][sid] = []
                analysis["valid"][sid].append(file_info)
            
            # --- 相似度初筛逻辑 ---
            if md5_hash: # 只有文件能正常读取才计算
                if md5_hash not in analysis["similarity"]:
                    analysis["similarity"][md5_hash] = []
                analysis["similarity"][md5_hash].append(file_info)

        # --- 2. 展示提交比例 ---
        st.divider()
        submitted_count = len(analysis["valid"])
        total_count = len(all_roster_ids)
        percent = int(submitted_count / total_count * 100) if total_count > 0 else 0
        
        c1, c2, c3 = st.columns([1, 1, 2])
        c1.metric("提交人数", f"{submitted_count} / {total_count}")
        c2.metric("提交比例", f"{percent}%")
        with c3:
            st.write("进度条")
            st.progress(percent / 100)

        # --- 3. 名单展示 (已交/未交/异常/重复/相似度) ---
        tab1, tab2, tab3, tab4 = st.tabs(["❌ 未交名单", "✅ 已交分析", "⚠️ 异常与重复", "👥 相似度初筛"])

        with tab1: # 未交名单
            missing_ids = sorted(list(all_roster_ids - set(analysis["valid"].keys())))
            if missing_ids:
                df_missing = pd.DataFrame([{"学号": i, "姓名": roster_dict[i]} for i in missing_ids])
                st.table(df_missing)
            else:
                st.success("🎉 全员交齐！")

        with tab2: # 已交分析 (含迟交)
            st.markdown("### 已交情况（含迟交分析）")
            done_data = []
            for sid, f_list in analysis["valid"].items():
                latest_f = max(f_list, key=lambda x: x["time"]) # 取最新版本
                done_data.append({
                    "学号": sid,
                    "姓名": roster_dict[sid],
                    "提交时间": latest_f["time"].strftime('%m-%d %H:%M'),
                    "状态": "⏰ 迟交" if latest_f["is_late"] else "正常",
                    "文件数": len(f_list)
                })
            df_done = pd.DataFrame(done_data).sort_values("学号")
            st.dataframe(df_done, use_container_width=True, hide_index=True)

        with tab3: # 异常与重复提交
            col_ex1, col_ex2 = st.columns(2)
            with col_ex1:
                st.subheader("❓ 异常文件名")
                st.caption("学号无法识别或不在花名册中的文件")
                if analysis["unknown"]:
                    for f_info in analysis["unknown"]:
                        st.write(f"- {f_info['name']} (MD5: {f_info['md5'] or 'N/A'})")
                else:
                    st.write("无异常")

            with col_ex2:
                st.subheader("👯 重复提交")
                st.caption("同一学号提交了多个文件，默认以最晚版本为准")
                dup_list = {sid: f_list for sid, f_list in analysis["valid"].items() if len(f_list) > 1}
                if dup_list:
                    for sid, f_list in dup_list.items():
                        st.warning(f"学号 {sid} ({roster_dict[sid]}) 提交了 {len(f_list)} 个文件")
                        for f_info in f_list:
                            st.write(f"  - {f_info['name']} (提交于: {f_info['time'].strftime('%m-%d %H:%M')})")
                else:
                    st.write("无重复提交")
        
        with tab4: # 相似度初筛
            st.subheader("👥 相似度初筛 (完全一致文件)")
            st.caption("此功能通过MD5哈希值检测文件内容完全相同的作业。")
            
            found_similarity = False
            for md5_hash, f_list in analysis["similarity"].items():
                if len(f_list) > 1: # 如果同一个哈希值对应多个文件，说明有完全相同的文件
                    found_similarity = True
                    st.warning(f"发现 {len(f_list)} 个文件内容完全一致 (MD5: {md5_hash[:8]}...)")
                    for f_info in f_list:
                        # 尝试获取学生信息
                        sid_from_file = extract_id(f_info['name'])
                        student_name = roster_dict.get(sid_from_file, "未知") if sid_from_file else "未知"
                        
                        st.write(
                            f"- **{f_info['name']}** (学号: {sid_from_file or '未知'}, 姓名: {student_name})"
                        )
            if not found_similarity:
                st.info("🥳 未发现内容完全相同的作业文件。")

    else:
        st.info("💡 请在程序目录下放置‘花名册.xlsx’和‘学生作业’文件夹。")