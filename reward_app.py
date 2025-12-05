import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
import io
from streamlit_drawable_canvas import st_canvas
import os # 匯入 os 以檢查檔案是否存在

# --- 1. 資料庫設定 ---
def init_db():
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS students
                 (name TEXT PRIMARY KEY, class_name TEXT, points INTEGER)''')
    c.execute('''CREATE TABLE IF NOT EXISTS rewards
                 (item_name TEXT PRIMARY KEY, cost INTEGER)''')
    c.execute('''CREATE TABLE IF NOT EXISTS logs
                 (timestamp TEXT, name TEXT, action TEXT, amount INTEGER, note TEXT)''')
    
    # 檢查欄位升級
    c.execute("PRAGMA table_info(students)")
    columns = [info[1] for info in c.fetchall()]
    if 'password' not in columns:
        c.execute("ALTER TABLE students ADD COLUMN password TEXT DEFAULT '123'")
    if 'is_first_login' not in columns:
        c.execute("ALTER TABLE students ADD COLUMN is_first_login INTEGER DEFAULT 1")
    
    conn.commit()
    conn.close()

# --- 資料庫操作函數 ---
def import_students_from_excel(df):
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    count = 0
    df.columns = [str(col).lower() for col in df.columns]
    if 'name' in df.columns and 'class_name' in df.columns:
        for _, row in df.iterrows():
            name = str(row['name']).strip() # 確保轉為字串並去空白
            class_name = row['class_name']
            c.execute("SELECT name FROM students WHERE name = ?", (name,))
            if c.fetchone() is None:
                # 預設密碼 123, 強制首次登入修改 (is_first_login=1)
                c.execute("INSERT INTO students (name, class_name, points, password, is_first_login) VALUES (?, ?, 0, '123', 1)", 
                          (name, class_name))
                count += 1
        conn.commit()
        conn.close()
        return True, count
    else:
        conn.close()
        return False, 0

def reset_password(name):
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    c.execute("UPDATE students SET password = '123', is_first_login = 1 WHERE name = ?", (name,))
    conn.commit()
    conn.close()

def change_student_password(name, new_password):
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    c.execute("UPDATE students SET password = ?, is_first_login = 0 WHERE name = ?", (new_password, name))
    conn.commit()
    conn.close()

def verify_student_login(name, password):
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    c.execute("SELECT password, is_first_login FROM students WHERE name = ?", (name,))
    data = c.fetchone()
    conn.close()
    if data and data[0] == password:
        return True, bool(data[1])
    return False, False

def add_points(name, class_name, points, reason):
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    c.execute("SELECT points FROM students WHERE name = ?", (name,))
    data = c.fetchone()
    if data is None:
        c.execute("INSERT INTO students (name, class_name, points, password, is_first_login) VALUES (?, ?, ?, '123', 1)", 
                  (name, class_name, points))
    else:
        new_points = data[0] + points
        c.execute("UPDATE students SET points = ? WHERE name = ?", (new_points, name))
        c.execute("UPDATE students SET class_name = ? WHERE name = ?", (class_name, name))
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("INSERT INTO logs VALUES (?, ?, ?, ?, ?)", 
              (timestamp, name, "獲得點數", points, reason))
    conn.commit()
    conn.close()

def add_reward_item(item_name, cost):
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    try:
        c.execute("INSERT INTO rewards (item_name, cost) VALUES (?, ?)", (item_name, cost))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()

def redeem_reward(name, item_name, cost):
    conn = sqlite3.connect('rewards.db')
    c = conn.cursor()
    c.execute("SELECT points FROM students WHERE name = ?", (name,))
    current_points = c.fetchone()[0]
    if current_points >= cost:
        new_points = current_points - cost
        c.execute("UPDATE students SET points = ? WHERE name = ?", (new_points, name))
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        c.execute("INSERT INTO logs VALUES (?, ?, ?, ?, ?)", 
                  (timestamp, name, "兌換獎品", -cost, f"兌換: {item_name}"))
        conn.commit()
        conn.close()
        return True, new_points
    else:
        conn.close()
        return False, current_points

def get_data(table_name):
    conn = sqlite3.connect('rewards.db')
    if table_name == 'students':
        df = pd.read_sql_query("SELECT * FROM students ORDER BY points DESC", conn)
    elif table_name == 'rewards':
        df = pd.read_sql_query("SELECT * FROM rewards ORDER BY cost ASC", conn)
    elif table_name == 'logs':
        df = pd.read_sql_query("SELECT * FROM logs ORDER BY timestamp DESC", conn)
    conn.close()
    return df

def convert_df_to_excel(df):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Sheet1')
    return output.getvalue()

# --- 主程式 ---

def main():
    st.set_page_config(page_title="仙草實驗小學集點系統", page_icon="🌿", layout="wide")
    init_db()

    # 初始化 Session State
    if "logged_in" not in st.session_state:
        st.session_state["logged_in"] = False
    if "user_role" not in st.session_state:
        st.session_state["user_role"] = None  # 'admin' or 'student'
    if "username" not in st.session_state:
        st.session_state["username"] = None
    if "need_change_pwd" not in st.session_state:
        st.session_state["need_change_pwd"] = False

    # --- 左側邊欄：登入與選單區 ---
    with st.sidebar:
        # ===== 修改處開始 =====
        # 這裡改為讀取本地圖片 'logo.jpg'
        # 如果找不到圖片，則顯示預設文字提醒
        img_path = "logo.jpg" 
        if os.path.exists(img_path):
            st.image(img_path, width=150) # 稍微加大寬度讓 Logo 更清楚
        else:
            # 如果使用者忘記放圖片，顯示備用圖示或文字
            st.warning("請確認目錄下有 logo.jpg")
            st.image("https://cdn-icons-png.flaticon.com/512/2202/2202112.png", width=80)
        # ===== 修改處結束 =====

        st.title("🌿 仙草實驗小學")
        
        # A. 未登入狀態：顯示登入框
        if not st.session_state["logged_in"]:
            st.header("系統登入")
            login_role = st.radio("請選擇身分", ["學生", "管理者"], horizontal=True)
            
            if login_role == "學生":
                st.info("學生請輸入帳號 (姓名/英文ID) 與密碼")
                login_user = st.text_input("帳號", placeholder="例如: Alice ")
                login_pwd = st.text_input("密碼", type="password")
                
                if st.button("學生登入", type="primary"):
                    if login_user and login_pwd:
                        success, is_first = verify_student_login(login_user, login_pwd)
                        if success:
                            st.session_state["logged_in"] = True
                            st.session_state["user_role"] = "student"
                            st.session_state["username"] = login_user
                            st.session_state["need_change_pwd"] = is_first
                            st.rerun()
                        else:
                            st.error("帳號或密碼錯誤")
                    else:
                        st.warning("請輸入完整資訊")

            elif login_role == "管理者":
                admin_pwd = st.text_input("校長密碼", type="password")
                if st.button("管理者登入", type="primary"):
                    if admin_pwd == "admin123":
                        st.session_state["logged_in"] = True
                        st.session_state["user_role"] = "admin"
                        st.session_state["username"] = "靜慧校長"
                        st.rerun()
                    else:
                        st.error("密碼錯誤")

        # B. 已登入狀態：顯示歡迎訊息與功能選單
        else:
            st.success(f"歡迎，{st.session_state['username']}！")
            
            # 登出按鈕
            if st.button("登出系統"):
                st.session_state["logged_in"] = False
                st.session_state["user_role"] = None
                st.session_state["username"] = None
                st.session_state["need_change_pwd"] = False
                st.rerun()
            
            st.divider()
            
            # 根據身分顯示選單
            if st.session_state["user_role"] == "admin":
                menu = st.radio("功能導覽", ["👩‍🏫 校長管理/給點", "📂 匯入與帳號管理", "📊 後台報表"])
            else:
                # 學生選單 (如果是強制改密碼狀態，鎖定選單)
                if st.session_state["need_change_pwd"]:
                    st.warning("⚠️ 請先修改密碼")
                    menu = "🔒 修改密碼"
                else:
                    menu = st.radio("功能導覽", ["🎁 獎品兌換", "🎨 畫布筆記"])

    # --- 主畫面內容區 ---
    
    # 1. 未登入時的主畫面
    if not st.session_state["logged_in"]:
        st.title("仙草實小集點系統")
        st.markdown("### 請在左側欄位登入系統 ⬅️")
        st.markdown("---")
        st.info("管理者 靜慧校長")

    # 2. 學生：強制修改密碼畫面
    elif st.session_state["user_role"] == "student" and st.session_state["need_change_pwd"]:
        st.title("🔐 首次登入 - 修改密碼")
        st.warning("為了帳號安全，請設定一組新的密碼。")
        
        with st.form("change_pwd_form"):
            new_p1 = st.text_input("設定新密碼", type="password")
            new_p2 = st.text_input("再次確認新密碼", type="password")
            
            if st.form_submit_button("確認修改"):
                if new_p1 and new_p1 == new_p2:
                    change_student_password(st.session_state["username"], new_p1)
                    st.session_state["need_change_pwd"] = False
                    st.success("密碼修改成功！")
                    st.rerun()
                else:
                    st.error("兩次密碼輸入不一致或為空，請重新輸入。")

    # 3. 正常功能畫面 (根據 menu 變數)
    else:
        # --- 管理者功能 ---
        if st.session_state["user_role"] == "admin":
            st.markdown(
                '<div style="font-size: 24px; font-weight: bold; margin-bottom: 20px;">管理者 靜慧校長</div>', 
                unsafe_allow_html=True
            )

            if menu == "👩‍🏫 校長管理/給點":
                st.header("👩‍🏫 給予鼓勵與獎品")
                tab1, tab2 = st.tabs(["➕ 給予鼓勵點數", "🎁 設定獎品"])
                
                with tab1:
                    with st.form("give_points"):
                        c1, c2 = st.columns(2)
                        s_class = c1.text_input("班級")
                        s_name = c2.text_input("學生姓名/帳號")
                        points = st.number_input("給予點數", min_value=1, value=10)
                        reason = st.text_input("理由")
                        if st.form_submit_button("送出鼓勵"):
                            add_points(s_name, s_class, points, reason)
                            st.success(f"已給予 {s_name} {points} 點！")
                
                with tab2:
                    with st.form("add_reward"):
                        r_name = st.text_input("獎品名稱")
                        r_cost = st.number_input("所需點數", value=50)
                        if st.form_submit_button("上架獎品"):
                            add_reward_item(r_name, r_cost)
                            st.success("獎品上架成功")
                    st.dataframe(get_data('rewards'), hide_index=True)

            elif menu == "📂 匯入與帳號管理":
                st.header("📂 學生資料與密碼管理")
                c1, c2 = st.columns(2)
                with c1:
                    st.subheader("📥 匯入學生 (支援英文名)")
                    uploaded_file = st.file_uploader("上傳 Excel", type=['xlsx'])
                    if uploaded_file and st.button("確認匯入"):
                        df = pd.read_excel(uploaded_file)
                        success, count = import_students_from_excel(df)
                        if success: st.success(f"匯入 {count} 筆資料")
                        else: st.error("匯入失敗")
                
                with c2:
                    st.subheader("🔑 重置密碼")
                    df_s = get_data('students')
                    if not df_s.empty:
                        target = st.selectbox("選擇學生", df_s['name'])
                        if st.button("重置密碼為 123"):
                            reset_password(target)
                            st.success(f"{target} 密碼已重置")

            elif menu == "📊 後台報表":
                st.header("📊 報表中心")
                t1, t2 = st.tabs(["學生名單", "歷程紀錄"])
                with t1:
                    df = get_data('students')
                    st.dataframe(df, use_container_width=True)
                with t2:
                    st.dataframe(get_data('logs'), use_container_width=True)

        # --- 學生功能 ---
        elif st.session_state["user_role"] == "student":
            who = st.session_state["username"]
            
            # 查詢點數
            conn = sqlite3.connect('rewards.db')
            c = conn.cursor()
            c.execute("SELECT points FROM students WHERE name = ?", (who,))
            res = c.fetchone()
            current_points = res[0] if res else 0
            conn.close()

            # 顯示標題與點數
            st.title(f"🎒 學生專區：{who}")
            st.metric("我的點數", f"{current_points} 點")

            if menu == "🎁 獎品兌換":
                st.subheader("🎁 獎品列表")
                df_rewards = get_data('rewards')
                for _, row in df_rewards.iterrows():
                    c1, c2, c3 = st.columns([3, 1, 1])
                    c1.write(f"**{row['item_name']}**")
                    c2.write(f"{row['cost']} 點")
                    if c3.button("兌換", key=f"btn_{row['item_name']}"):
                        ok, bal = redeem_reward(who, row['item_name'], row['cost'])
                        if ok:
                            st.balloons()
                            st.success("兌換成功！")
                            st.rerun()
                        else:
                            st.error("點數不足")

            elif menu == "🎨 畫布筆記":
                st.subheader("🎨 畫布筆記")
                st.info("規則：主體請用「黑色中性筆」，重點請用「輔助螢光筆」。")
                
                tool = st.radio("工具", ["✒️ 中性筆 (黑)", "🖍️ 螢光筆"], horizontal=True)
                
                if "螢光筆" in tool:
                    sw = 15
                    sc = st.color_picker("顏色", "#FFFF00") + "50"
                else:
                    sw = 2
                    sc = "#000000"

                bg_url = "https://upload.wikimedia.org/wikipedia/commons/bd/bd/Graph_paper_mm_blue.png"
                
                st_canvas(
                    fill_color="rgba(255, 165, 0, 0.3)",
                    stroke_width=sw,
                    stroke_color=sc,
                    background_image=bg_url,
                    background_color="#FFFFFF",
                    update_streamlit=True,
                    height=500,
                    width=700,
                    drawing_mode="freedraw",
                    key="canvas",
                )

if __name__ == '__main__':
    main()