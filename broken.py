import json
import os
import streamlit as st
from openai import OpenAI
from pypdf import PdfReader
from supabase import create_client


st.set_page_config(page_title="\ub098\ub9cc\uc758 \uba54\ubaa8\uc7a5", page_icon=":memo:")


# 앱에서 사용하는 세션 상태를 처음 실행할 때 초기화합니다.
def initialize_state():
    defaults = {
        "pdf_name": None,
        "pdf_pages": [],
        "pdf_summary": None,
        "pdf_quiz": None,
        "quiz_answers": {},
        "chat_messages": [],
        "review_index": 0,
        "tutor_session_id": None,
        "tutor_session_loaded": False,
        "tutor_view": "list",
        "memo_input": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


# 입력한 텍스트를 저장 시각과 함께 메모 목록에 추가합니다.
@st.cache_resource
def get_supabase_client():
    try:
        supabase_url = st.secrets["SUPABASE_URL"]
        supabase_key = st.secrets["SUPABASE_KEY"]
    except Exception as error:
        raise RuntimeError(
            ".streamlit/secrets.toml에 SUPABASE_URL과 SUPABASE_KEY를 설정해 주세요."
        ) from error
    if not supabase_url or not supabase_key:
        raise RuntimeError("Supabase 연결 정보가 비어 있습니다.")
    return create_client(supabase_url, supabase_key)


# 요약과 퀴즈를 새 tutor_sessions 행에 저장하고 생성된 id를 URL에 기록합니다.
def create_tutor_session(summary, quiz):
    response = get_supabase_client().table("tutor_sessions").insert(
        {"summary": summary, "quiz": quiz, "chat_history": []}
    ).execute()
    if not response.data:
        raise RuntimeError("tutor_sessions 저장 결과가 비어 있습니다.")
    session_id = response.data[0]["id"]
    st.session_state.tutor_session_id = session_id
    st.query_params["session_id"] = str(session_id)
    return session_id


# URL의 session_id로 tutor_sessions 행을 조회해 요약·퀴즈·대화를 복원합니다.
def restore_tutor_session():
    if st.session_state.tutor_session_loaded:
        return
    session_id = st.query_params.get("session_id")
    if not session_id:
        st.session_state.tutor_session_loaded = True
        return
    try:
        response = get_supabase_client().table("tutor_sessions").select(
            "id, summary, quiz, chat_history"
        ).eq("id", session_id).single().execute()
        if response.data:
            row = response.data
            st.session_state.tutor_session_id = row["id"]
            st.session_state.pdf_summary = row.get("summary")
            st.session_state.pdf_quiz = row.get("quiz")
            st.session_state.chat_messages = row.get("chat_history") or []
            st.session_state.tutor_view = "detail"
    except Exception as error:
        st.warning(f"저장된 튜터 세션을 불러오지 못했습니다: {error}")
    st.session_state.tutor_session_loaded = True


# 현재 대화 기록을 해당 tutor_sessions 행의 chat_history에 갱신합니다.
def sync_chat_history():
    session_id = st.session_state.tutor_session_id
    if session_id is None:
        return
    get_supabase_client().table("tutor_sessions").update(
        {"chat_history": st.session_state.chat_messages}
    ).eq("id", session_id).execute()


def save_memo(text):
    text = text.strip()
    if not text:
        return False
    get_supabase_client().table("memos").insert({"content": text}).execute()
    return True


def fetch_memos(sort_option):
    client = get_supabase_client()
    query = client.table("memos").select("id, content, created_at")
    if sort_option == "\uac00\ub098\ub2e4\uc21c":
        response = query.order("content", desc=False).execute()
    elif sort_option == "\ub0a0\uc9dc\uc21c(\ucd5c\uc2e0)":
        response = query.order("created_at", desc=True).execute()
    else:
        response = query.order("created_at", desc=False).execute()
    return response.data or []


def delete_memo(memo_id):
    get_supabase_client().table("memos").delete().eq("id", memo_id).execute()


# 정렬 기준에 맞춰 메모 목록을 정렬하고 원래 인덱스도 함께 반환합니다.
def sort_memos(sort_option):
    return fetch_memos(sort_option)


# 저장된 메모를 미리보기, 더보기, 삭제 버튼과 함께 표시합니다.
def render_memo_list():
    st.subheader("\uc800\uc7a5\ub41c \uba54\ubaa8")
    sort_option = st.selectbox(
        "\uc815\ub82c \uae30\uc900",
        ["\ub0a0\uc9dc\uc21c(\ucd5c\uc2e0)", "\ub0a0\uc9dc\uc21c(\uc624\ub798\ub41c)", "\uac00\ub098\ub2e4\uc21c"],
    )
    try:
        memos = sort_memos(sort_option)
    except Exception as error:
        st.error(f"\uba54\ubaa8\ub97c \ubd88\ub7ec\uc624\ub294 \uc911 \uc624\ub958\uac00 \ubc1c\uc0dd\ud588\uc2b5\ub2c8\ub2e4: {error}")
        return
    if not memos:
        st.info("\uc800\uc7a5\ub41c \uba54\ubaa8\uac00 \uc5c6\uc2b5\ub2c8\ub2e4.")
        return

    for memo in memos:
        memo_id = memo["id"]
        text = memo.get("content", "")
        saved_at = memo.get("created_at", "\uc2dc\uac01 \uc5c6\uc74c")
        memo_column, button_column = st.columns([5, 1])
        with memo_column:
            st.caption(f"\uc800\uc7a5 \uc2dc\uac01: {saved_at}")
            expanded_key = f"expanded_{memo_id}"
            expanded = st.session_state.get(expanded_key, False)
            st.text(text if expanded or len(text) <= 50 else text[:50] + "...")
            if len(text) > 50 and st.button(
                "\uc811\uae30" if expanded else "\ub354\ubcf4\uae30",
                key=f"more_{memo_id}",
            ):
                st.session_state[expanded_key] = not expanded
                st.rerun()
        with button_column:
            if st.button("\uc0ad\uc81c", key=f"delete_{memo_id}"):
                try:
                    delete_memo(memo_id)
                    st.rerun()
                except Exception as error:
                    st.error(f"\uba54\ubaa8 \uc0ad\uc81c \uc2e4\ud328: {error}")


# 메모 화면에서 직접 입력한 내용을 저장하고 목록을 표시합니다.
def render_memo_page():
    st.title("\ub098\ub9cc\uc758 \uba54\ubaa8\uc7a5")
    with st.form("memo_form", clear_on_submit=True):
        memo_text = st.text_area(
            "\uba54\ubaa8\ub97c \uc785\ub825\ud558\uc138\uc694",
            placeholder="\uc624\ub298 \uae30\uc5b5\ud560 \ub0b4\uc6a9\uc744 \uc801\uc5b4 \ubcf4\uc138\uc694.",
            key="memo_input",
        )
        save_clicked = st.form_submit_button("\uc800\uc7a5")
    if save_clicked:
        if save_memo(memo_text):
            st.success("\uba54\ubaa8\ub97c \uc800\uc7a5\ud588\uc2b5\ub2c8\ub2e4.")
        else:
            st.warning("\ub0b4\uc6a9\uc744 \uc785\ub825\ud55c \ub4a4 \uc800\uc7a5\ud574 \uc8fc\uc138\uc694.")
    render_memo_list()


# Streamlit secrets 또는 환경 변수에서 OpenAI API 키를 읽습니다.
def get_openai_api_key():
    try:
        return st.secrets["OPENAI_API_KEY"]
    except Exception:
        return os.getenv("OPENAI_API_KEY")


# OpenAI API에 PDF 텍스트를 보내 지정된 JSON 형식의 요약을 생성합니다.
def generate_pdf_summary(pdf_text):
    api_key = get_openai_api_key()
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY가 없습니다. .streamlit/secrets.toml 또는 환경 변수에 설정해 주세요."
        )

    client = OpenAI(api_key=api_key)
    system_prompt = (
        "\ud575\uc2ec \uc694\uc57d(3\ubb38\uc7a5), \uc8fc\uc694 \ud0a4\uc6cc\ub4dc(5\uac1c), "
        "\ub09c\uc774\ub3c4(\uc0c1/\uc911/\ud558)\ub97c JSON \ud615\uc2dd\uc73c\ub85c \ubc18\ud658\ud574."
        ' JSON \ud0a4\ub294 "summary", "keywords", "difficulty"\ub97c \uc0ac\uc6a9\ud574.'
        ' "summary"\ub294 \ubb38\uc7a5 3\uac1c\uc758 \ubb38\uc790\uc5f4, "keywords"\ub294 \ubb38\uc790\uc5f4 5\uac1c, '
        '"difficulty"\ub294 "\uc0c1", "\uc911", "\ud558" \uc911 \ud558\ub098\uc5ec\uc57c \ud574.'
    )
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": pdf_text},
        ],
    )
    return json.loads(response.choices[0].message.content)


# 요약 JSON을 핵심 요약, 키워드, 난이도 항목으로 나눠 화면에 표시합니다.
# 기존 PDF 요약 텍스트만 OpenAI API에 보내 3문항 퀴즈 JSON을 생성합니다.
def generate_quiz(summary_text):
    api_key = get_openai_api_key()
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY\uac00 \uc5c6\uc2b5\ub2c8\ub2e4. .streamlit/secrets.toml \ub610\ub294 \ud658\uacbd \ubcc0\uc218\uc5d0 \uc124\uc815\ud574 \uc8fc\uc138\uc694."
        )

    system_prompt = """\ub2f9\uc2e0\uc740 \ud559\uc2b5 \ud034\uc988\ub97c \ub9cc\ub4dc\ub294 \ub3c4\uc6b0\ubbf8\uc785\ub2c8\ub2e4.
\uc8fc\uc5b4\uc9c4 \uc694\uc57d\uc744 \ubc14\ud0d5\uc73c\ub85c 4\uc9c0\uc120\ub2e4 \ud034\uc988 3\ubb38\ud56d\uc744 \ub9cc\ub4dc\uc138\uc694.
\uac01 \ubb38\ud56d\uc740 question, options(4\uac1c), answer(\uc815\ub2f5 \uc778\ub371\uc2a4, 0\ubd80\ud130 \uc2dc\uc791), explanation\uc744 \ud3ec\ud568\ud574\uc57c \ud569\ub2c8\ub2e4.
\uacb0\uacfc\ub294 {"questions": [...]} \ud615\ud0dc\uc758 JSON\uc73c\ub85c \ubc18\ud658\ud558\uc138\uc694.
"""
    response = OpenAI(api_key=api_key).chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": summary_text},
        ],
    )
    return json.loads(response.choices[0].message.content)


def render_summary(summary):
    st.subheader("\uc694\uc57d \uacb0\uacfc")
    summary_text = summary.get("summary", [])
    if isinstance(summary_text, list):
        st.markdown("\n".join(f"- {sentence}" for sentence in summary_text))
    else:
        st.write(summary_text)
    keywords = summary.get("keywords", [])
    st.write("\ud83d\udccc **\uc8fc\uc694 \ud0a4\uc6cc\ub4dc**:", ", ".join(keywords))
    difficulty = summary.get("difficulty", "\ubbf8\uc815")
    st.write(f"\ud83c\udf93 **\ub09c\uc774\ub3c4**: {difficulty}")


# PDF를 업로드하고 페이지별 텍스트, 요약, 메모 저장 기능을 표시합니다.
# 생성된 퀴즈를 문항별 보기와 선택 답안의 정오 판정으로 표시합니다.
def render_quiz(quiz):
    st.subheader("\ud83e\udde0 \ud559\uc2b5 \ud034\uc988")
    for question_number, question in enumerate(quiz.get("questions", []), start=1):
        st.markdown(f"**{question_number}. {question.get('question', '')}**")
        options = question.get("options", [])
        answer_index = question.get("answer")
        selected = st.radio(
            "\ubcf4\uae30\ub97c \uc120\ud0dd\ud558\uc138\uc694",
            options,
            index=None,
            key=f"quiz_choice_{question_number}",
            label_visibility="collapsed",
        )
        if selected is not None:
            selected_index = options.index(selected)
            st.session_state.quiz_answers[question_number] = selected_index
            if selected_index == answer_index:
                st.success("\uc815\ub2f5\uc785\ub2c8\ub2e4!")
            else:
                st.error(f"\uc624\ub2f5\uc785\ub2c8\ub2e4. \uc815\ub2f5: {options[answer_index]}")
            st.info(f"\ud574\uc124: {question.get('explanation', '')}")
        st.divider()


# 퀴즈에서 사용자가 틀린 문제만 추려 문제 번호와 함께 반환합니다.
def get_wrong_questions():
    wrong = []
    quiz = st.session_state.pdf_quiz or {}
    for number, question in enumerate(quiz.get("questions", []), start=1):
        selected = st.session_state.quiz_answers.get(number)
        if selected is not None and selected != question.get("answer"):
            wrong.append((number, question))
    return wrong


# 문서, 요약, 퀴즈, 오답 정보를 포함해 튜터 답변을 생성합니다.
def ask_tutor(user_prompt):
    summary = st.session_state.pdf_summary or {}
    quiz = st.session_state.pdf_quiz or {}
    wrong = get_wrong_questions()
    summary_text = summary.get("summary", []) if isinstance(summary, dict) else []
    document_text = "\n\n".join(st.session_state.pdf_pages)
    system_prompt = f"""당신은 PDF 학습 튜터입니다.
문서 원문, 요약, 퀴즈 전체, 사용자가 틀린 문제를 참고해 질문에 답하세요.
문서 원문:
{document_text}

요약:
{summary_text}

퀴즈 전체:
{json.dumps(quiz, ensure_ascii=False)}

틀린 문제:
{json.dumps([{"number": n, "question": q} for n, q in wrong], ensure_ascii=False)}
"""
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(st.session_state.chat_messages)
    messages.append({"role": "user", "content": user_prompt})
    response = OpenAI(api_key=get_openai_api_key()).chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
    )
    return response.choices[0].message.content


# 질문하기 탭에서 일반 대화와 틀린 문제 복습 대화를 표시합니다.
# 문서·요약·퀴즈·오답을 포함한 시스템 프롬프트로 튜터 답변을 생성합니다.
def ask_tutor(user_prompt):
    summary = st.session_state.pdf_summary or {}
    quiz = st.session_state.pdf_quiz or {}
    wrong = get_wrong_questions()
    summary_text = summary.get("summary", []) if isinstance(summary, dict) else []
    document_text = "\n\n".join(st.session_state.pdf_pages)
    system_prompt = (
        "\ub2f9\uc2e0\uc740 PDF \ud559\uc2b5 \ud29c\ud130\uc785\ub2c8\ub2e4. "
        "\ubb38\uc11c \uc6d0\ubb38, \uc694\uc57d, \ud034\uc988 \uc804\uccb4, \ud2c0\ub9b0 \ubb38\uc81c\ub97c \ucc38\uace0\ud574 \uc9c8\ubb38\uc5d0 \ub2f5\ud558\uc138\uc694.\n\n"
        f"\ubb38\uc11c \uc6d0\ubb38:\n{document_text}\n\n"
        f"\uc694\uc57d:\n{summary_text}\n\n"
        f"\ud034\uc988 \uc804\uccb4:\n{json.dumps(quiz, ensure_ascii=False)}\n\n"
        f"\ud2c0\ub9b0 \ubb38\uc81c:\n{json.dumps([{'number': n, 'question': q} for n, q in wrong], ensure_ascii=False)}"
    )
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(st.session_state.chat_messages)
    messages.append({"role": "user", "content": user_prompt})
    response = OpenAI(api_key=get_openai_api_key()).chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
    )
    return response.choices[0].message.content


def render_question_tab():
    st.subheader("\uc9c8\ubb38\ud558\uae30")
    wrong_questions = get_wrong_questions()
    if wrong_questions and st.button("\ud2c0\ub9b0 \ubb38\uc81c \ubcf5\uc2b5\ud558\uae30"):
        st.session_state.review_index = 0
        number, question = wrong_questions[0]
        prompt = f"\ud2c0\ub9b0 \ubb38\uc81c {number}\ubc88\uc744 \ud558\ub098\uc529 \ubcf5\uc2b5\ud574 \uc8fc\uc138\uc694. \ubb38\uc81c\uc640 \uc815\ub2f5, \uc65c \ud2c0\ub838\ub294\uc9c0\ub97c \uc124\uba85\ud558\uace0 \ub2e4\uc74c \ubb38\uc81c\ub294 \uc544\uc9c1 \ub9d0\ud558\uc9c0 \ub9c8\uc138\uc694: {question}"
        try:
            answer = ask_tutor(prompt)
            st.session_state.chat_messages.extend(
                [{"role": "user", "content": "\ud2c0\ub9b0 \ubb38\uc81c \ubcf5\uc2b5\ud558\uae30"}, {"role": "assistant", "content": answer}]
            )
            sync_chat_history()
        except Exception as error:
            st.error(f"\ud29c\ud130 \uc751\ub2f5 \uc2e4\ud328: {error}")
        st.rerun()

    if st.session_state.review_index < len(wrong_questions) - 1 and st.session_state.chat_messages:
        if st.button("\ub2e4\uc74c \ud2c0\ub9b0 \ubb38\uc81c \uc124\uba85"):
            st.session_state.review_index += 1
            number, question = wrong_questions[st.session_state.review_index]
            try:
                answer = ask_tutor(f"\uc774\uc81c \ud2c0\ub9b0 \ubb38\uc81c {number}\ubc88\uc744 \uc124\uba85\ud574 \uc8fc\uc138\uc694: {question}")
                st.session_state.chat_messages.append({"role": "assistant", "content": answer})
                sync_chat_history()
            except Exception as error:
                st.error(f"\ud29c\ud130 \uc751\ub2f5 \uc2e4\ud328: {error}")
            st.rerun()

    for message in st.session_state.chat_messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])
    user_question = st.chat_input("\ubb38\uc11c\ub098 \ud034\uc988\uc5d0 \ub300\ud574 \ubb3c\uc5b4\ubcf4\uc138\uc694")
    if user_question:
        st.session_state.chat_messages.append({"role": "user", "content": user_question})
        with st.spinner("\ud29c\ud130\uac00 \ub2f5\ubcc0\ud558\ub294 \uc911..."):
            try:
                answer = ask_tutor(user_question)
                st.session_state.chat_messages.append({"role": "assistant", "content": answer})
                sync_chat_history()
            except Exception as error:
                st.error(f"\ud29c\ud130 \uc751\ub2f5 \uc2e4\ud328: {error}")
        st.rerun()


# PDF를 추출한 뒤 요약·퀴즈·질문하기 하위 탭을 자동으로 준비합니다.
def render_tutor_page():
    st.title("\ub098\ub9cc\uc758 \ud29c\ud130")
    uploaded_pdf = st.file_uploader(
        "PDF \ud30c\uc77c\uc744 \uc120\ud0dd\ud558\uc138\uc694",
        type=["pdf"],
    )
    if uploaded_pdf is not None and uploaded_pdf.name != st.session_state.pdf_name:
        try:
            reader = PdfReader(uploaded_pdf)
            st.session_state.pdf_pages = [page.extract_text() or "" for page in reader.pages]
            st.session_state.pdf_name = uploaded_pdf.name
            st.session_state.pdf_summary = None
            st.session_state.pdf_quiz = None
            st.session_state.quiz_answers = {}
            st.session_state.chat_messages = []
            st.session_state.tutor_session_id = None
            if "session_id" in st.query_params:
                del st.query_params["session_id"]
            with st.spinner("\uc694\uc57d\uc744 \uc0dd\uc131\ud558\ub294 \uc911..."):
                st.session_state.pdf_summary = generate_pdf_summary(
                    "\\n\\n".join(st.session_state.pdf_pages)
                )
            summary = st.session_state.pdf_summary.get("summary", [])
            summary_text = "\\n".join(summary) if isinstance(summary, list) else str(summary)
            with st.spinner("\ud034\uc988\ub97c \uc0dd\uc131\ud558\ub294 \uc911..."):
                st.session_state.pdf_quiz = generate_quiz(summary_text)
            create_tutor_session(st.session_state.pdf_summary, st.session_state.pdf_quiz)
        except Exception as error:
            st.error(f"PDF \ucc98\ub9ac \uc2e4\ud328: {error}")

    if not st.session_state.pdf_pages and not st.session_state.pdf_summary:
        st.info("\uba3c\uc800 PDF\ub97c \uc5c5\ub85c\ub4dc\ud574 \uc8fc\uc138\uc694.")
        return

    for page_number, page_text in enumerate(st.session_state.pdf_pages, start=1):
        with st.expander(f"\ud398\uc774\uc9c0 {page_number}", expanded=False):
            st.text(page_text or "(\ucd94\ucd9c\ub41c \ud14d\uc2a4\ud2b8 \uc5c6\uc74c)")

    summary_tab, quiz_tab, question_tab = st.tabs(["\uc694\uc57d", "\ud034\uc988", "\uc9c8\ubb38\ud558\uae30"])
    with summary_tab:
        if st.session_state.pdf_summary:
            render_summary(st.session_state.pdf_summary)
        else:
            st.info("\uc694\uc57d\uc744 \uc0dd\uc131\ud560 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4.")
    with quiz_tab:
        if st.session_state.pdf_quiz:
            render_quiz(st.session_state.pdf_quiz)
        else:
            st.info("\ud034\uc988\ub97c \uc0dd\uc131\ud560 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4.")
    with question_tab:
        render_question_tab()


def render_pdf_page():
    st.title("PDF \uc5c5\ub85c\ub4dc")
    uploaded_pdf = st.file_uploader(
        "PDF \ud30c\uc77c\uc744 \uc120\ud0dd\ud558\uc138\uc694",
        type=["pdf"],
        help="PDF\ub97c \ud398\uc774\uc9c0\ubcc4\ub85c \ud655\uc778\ud558\uace0 \uba54\ubaa8\ub85c \uc800\uc7a5\ud560 \uc218 \uc788\uc2b5\ub2c8\ub2e4.",
    )
    if uploaded_pdf is not None and uploaded_pdf.name != st.session_state.pdf_name:
        try:
            reader = PdfReader(uploaded_pdf)
            st.session_state.pdf_pages = [page.extract_text() or "" for page in reader.pages]
            st.session_state.pdf_name = uploaded_pdf.name
            st.session_state.pdf_summary = None
            st.session_state.pdf_quiz = None
            st.session_state.quiz_answers = {}
        except Exception as error:
            st.error(f"PDF\ub97c \uc77d\ub294 \uc911 \uc624\ub958\uac00 \ubc1c\uc0dd\ud588\uc2b5\ub2c8\ub2e4: {error}")
            st.session_state.pdf_pages = []

    if not st.session_state.pdf_pages:
        st.info("\uc5c5\ub85c\ub4dc\ud55c PDF\uac00 \uc5c6\uc2b5\ub2c8\ub2e4.")
        return

    st.success(f"{len(st.session_state.pdf_pages)}\uac1c \ud398\uc774\uc9c0\ub97c \ucd94\ucd9c\ud588\uc2b5\ub2c8\ub2e4.")
    for page_number, page_text in enumerate(st.session_state.pdf_pages, start=1):
        with st.expander(f"\ud398\uc774\uc9c0 {page_number}", expanded=True):
            st.text(page_text or "(\ucd94\ucd9c\ub41c \ud14d\uc2a4\ud2b8 \uc5c6\uc74c)")

    extracted_text = "\n\n".join(st.session_state.pdf_pages).strip()
    if extracted_text:
        if st.button("\ucd94\ucd9c \ud14d\uc2a4\ud2b8\ub97c \uba54\ubaa8\ub85c \uc800\uc7a5"):
            save_memo(extracted_text)
            st.success("\ucd94\ucd9c\ud55c PDF \ud14d\uc2a4\ud2b8\ub97c \uba54\ubaa8\ub85c \uc800\uc7a5\ud588\uc2b5\ub2c8\ub2e4.")
        if st.button("OpenAI\ub85c PDF \uc694\uc57d\ud558\uae30"):
            with st.spinner("\uc694\uc57d\uc744 \uc0dd\uc131\ud558\ub294 \uc911..."):
                try:
                    st.session_state.pdf_summary = generate_pdf_summary(extracted_text)
                except Exception as error:
                    st.error(f"OpenAI \uc694\uc57d \uc0dd\uc131 \uc2e4\ud328: {error}")
    if st.session_state.pdf_summary:
        render_summary(st.session_state.pdf_summary)
        summary = st.session_state.pdf_summary.get("summary", [])
        summary_text = "\n".join(summary) if isinstance(summary, list) else str(summary)
        if summary_text and st.button("\uc694\uc57d\uc73c\ub85c \ud034\uc988 \uc0dd\uc131"):
            with st.spinner("\ud034\uc988\ub97c \uc0dd\uc131\ud558\ub294 \uc911..."):
                try:
                    st.session_state.pdf_quiz = generate_quiz(summary_text)
                    st.session_state.quiz_answers = {}
                except Exception as error:
                    st.error(f"\ud034\uc988 \uc0dd\uc131 \uc2e4\ud328: {error}")
    if st.session_state.pdf_quiz:
        render_quiz(st.session_state.pdf_quiz)


# 사이드바에서 현재 화면 메뉴를 선택합니다.
# tutor_sessions를 최신순으로 조회해 세션 목록을 매번 새로 가져옵니다.
def fetch_tutor_sessions():
    response = get_supabase_client().table("tutor_sessions").select(
        "id, summary, created_at"
    ).order("created_at", desc=True).execute()
    return response.data or []


# 세션 목록에서 생성 시각과 요약 앞부분을 표시합니다.
def render_tutor_session_list():
    st.subheader("\uc9c0\ub09c \ud29c\ud130 \uc138\uc158")
    if st.button("\uc0c8 PDF\ub85c \uc2dc\uc791\ud558\uae30"):
        st.session_state.tutor_view = "upload"
        st.session_state.pdf_pages = []
        st.session_state.pdf_summary = None
        st.session_state.pdf_quiz = None
        st.session_state.chat_messages = []
        st.session_state.tutor_session_id = None
        if "session_id" in st.query_params:
            del st.query_params["session_id"]
        st.rerun()

    try:
        sessions = fetch_tutor_sessions()
    except Exception as error:
        st.error(f"\uc138\uc158 \ubaa9\ub85d\uc744 \ubd88\ub7ec\uc624\ub294 \uc911 \uc624\ub958\uac00 \ubc1c\uc0dd\ud588\uc2b5\ub2c8\ub2e4: {error}")
        return
    if not sessions:
        st.info("\uc800\uc7a5\ub41c \ud29c\ud130 \uc138\uc158\uc774 \uc5c6\uc2b5\ub2c8\ub2e4.")
        return

    for session in sessions:
        summary = session.get("summary") or {}
        summary_value = summary.get("summary", "") if isinstance(summary, dict) else str(summary)
        if isinstance(summary_value, list):
            summary_value = " ".join(summary_value)
        preview = str(summary_value).replace("\n", " ")[:120]
        created_at = session.get("created_at", "\uc2dc\uac01 \uc5c6\uc74c")
        label = f"{created_at}  |  {preview}"
        if st.button(label or str(session["id"]), key=f"session_{session['id']}"):
            st.query_params["session_id"] = str(session["id"])
            st.session_state.tutor_session_loaded = False
            st.session_state.tutor_view = "detail"
            st.rerun()


# 업로드 화면과 세션 상세 화면에 목록으로 돌아가기 버튼을 표시합니다.
def render_tutor_back_button():
    if st.button("\ubaa9\ub85d\uc73c\ub85c \ub3cc\uc544\uac00\uae30"):
        st.session_state.tutor_view = "list"
        st.session_state.tutor_session_loaded = True
        st.session_state.tutor_session_id = None
        st.session_state.pdf_pages = []
        st.session_state.pdf_summary = None
        st.session_state.pdf_quiz = None
        st.session_state.chat_messages = []
        if "session_id" in st.query_params:
            del st.query_params["session_id"]
        st.rerun()


# 나만의 튜터에서 목록·업로드·상세 화면 중 현재 화면을 렌더링합니다.
def render_tutor_home():
    st.title("\ub098\ub9cc\uc758 \ud29c\ud130")
    view = st.session_state.tutor_view
    if view == "list":
        render_tutor_session_list()
    else:
        render_tutor_back_button()
        render_tutor_page()


# ?ъ씠?쒕컮?먯꽌 ?꾩옱 ?붾㈃ 硫붾돱瑜??좏깮?⑸땲??
def render_sidebar():
    with st.sidebar:
        st.header("\uba54\ub274")
        return st.radio("\uae30\ub2a5 \uc120\ud0dd", ["\uba54\ubaa8", "\ub098\ub9cc\uc758 \ud29c\ud130"])


# 선택한 메뉴에 맞는 화면을 렌더링합니다.
def main():
    initialize_state()
    restore_tutor_session()
    selected_menu = render_sidebar()
    if selected_menu == "\uba54\ubaa8":
        render_memo_page()
    else:
        render_tutor_home()


main()
