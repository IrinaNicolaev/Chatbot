# streamlit_app.py
import pandas as pd
import streamlit as st

from db_connection import create_engine_from_env, test_connection
from agents import SQLAgentSystem, agent_chain
from pdf_exporter import table_to_pdf_bytes


# --------------------------------------
# PAGE CONFIG
# --------------------------------------
st.set_page_config(
    page_title="Operational Portal - AI Chatbot",
    layout="wide",
)


# --------------------------------------
# GLOBAL CSS (FULL WIDTH + CLEAN INPUT)
# --------------------------------------
st.markdown(
    """
    <style>

    body {
        background-color: #f5f6fa;
    }

    .block-container {
        max-width: 100% !important;
        padding-top: 1.5rem !important;
        padding-left: 2rem !important;
        padding-right: 2rem !important;
        padding-bottom: 6rem !important;
    }

    /* PAGE TITLES */
    .page-title {
        font-size: 2rem;
        font-weight: 700;
        color: #2c3e50;
    }

    .page-subtitle {
        font-size: 1rem;
        color: #718096;
        margin-bottom: 1.5rem;
    }

    /* CHAT HISTORY CONTAINER */
    .chat-container {
        background: white;
        border-radius: 12px;
        padding: 1.5rem 2rem;
        box-shadow: 0 1px 3px rgba(0,0,0,0.06);
        margin-bottom: 0rem;
    }

    /* CHAT BUBBLES */
    .user-msg {
        background: #e3f2fd;
        padding: 0.8rem 1.2rem;
        border-radius: 16px;
        max-width: 80%;
        margin-left: auto;
        margin-bottom: 0.3rem;
    }

    .bot-msg {
        background: #f1f8e9;
        padding: 0.8rem 1.2rem;
        border-radius: 16px;
        max-width: 80%;
        margin-bottom: 0.3rem;
    }

    .user-label {
        text-align: right;
        font-size: 0.8rem;
        color: #1565c0;
        font-weight: 600;
        margin-bottom: 0.1rem;
    }

    .bot-label {
        font-size: 0.8rem;
        color: #558b2f;
        font-weight: 600;
        margin-bottom: 0.1rem;
    }

    /* INPUT WRAPPER
       - default: NU sunt mesaje → input jos de tot
    */
    /* INPUT WRAPPER – bară fixă jos */
.input-container {
    position: fixed !important;
    left: 0 !important;
    right: 0 !important;
    bottom: 0 !important;          /* lipit de jos */
    width: 100% !important;
    background: white !important;  /* înapoi pe alb */
    box-shadow: 0 -2px 10px rgba(0,0,0,0.08) !important;
    border-top: 1px solid #e2e8f0 !important;
    z-index: 1000 !important;
    padding: 0.75rem 2rem !important;  /* puțin spațiu interior */
    height: auto !important;          /* nu mai forțăm 200px */
}

    /* Când există mesaje, wrapperul .has-messages schimbă margin-top */
    .has-messages .input-container {
        margin-top: 1.5rem;   /* aproape de chat */
    }

    /* ASCUNDEM LABEL-UL TEHNIC */
    .input-container label {
        display: none !important;
    }

    /* ASCUNDEM INSTRUCȚIUNILE TIP "Press Enter to submit" */
    [data-testid="input-instructions"],
    .stTextInputInstructions,
    .input-container small {
        display: none !important;
    }

    /* FULL WIDTH INPUT */
    .stTextInput {
        width: 100% !important;
        border: none !important;
        box-shadow: none !important;
    }

    .stTextInput > div {
        width: 100% !important;
        border: none !important;
        background: transparent !important;
        box-shadow: none !important;
    }

    /* INPUT PILL VERDE */
    .stTextInput > div > div {
        background: white !important;
        border: 2px solid #5aa020 !important;
        border-radius: 28px !important;
        padding: 0 !important;
        box-shadow: none !important;
    }

    .stTextInput > div > div > input {
        padding: 0.75rem 1.5rem !important;
        border: none !important;
        outline: none !important;
        background: transparent !important;
        color: #2c3e50 !important;
        font-size: 1rem !important;
    }

    /* FOCUS EFFECT */
    .stTextInput > div > div:focus-within {
        border: 2px solid #5aa020 !important;
        box-shadow: 0 0 0 3px rgba(90,160,32,0.15) !important;
    }

    /* BUTTON */
    .stButton > button {
        border-radius: 24px;
        padding: 0.6rem 2.5rem;
        background-color: #5aa020;
        color: white;
        border: none;
        font-weight: 600;
        font-size: 1rem;
        cursor: pointer;
    }

    .stButton > button:hover {
        background-color: #4a8a18;
    }

    /* Remove Streamlit Branding */
    #MainMenu, footer, header, .stDeployButton {display:none !important;}

    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------
# INIT AGENT
# --------------------------------------
@st.cache_resource
def init_agent() -> SQLAgentSystem:
    engine = create_engine_from_env()
    test_connection(engine)
    return SQLAgentSystem(engine)

agent = init_agent()


# --------------------------------------
# SESSION STATE
# --------------------------------------
if "messages" not in st.session_state:
    st.session_state["messages"] = []


# --------------------------------------
# PAGE HEADER
# --------------------------------------
st.markdown(
    '<div class="page-title">What can I help with?</div>',
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="page-subtitle">Ask anything about the data in your PostgreSQL database (natural language).</div>',
    unsafe_allow_html=True,
)


# --------------------------------------
# WRAPPER PENTRU CHAT + INPUT
#   - dacă avem mesaje => <div class="has-messages"> ... </div>
#   - dacă NU avem mesaje => nu punem clasa, input rămâne la 8rem
# --------------------------------------



# --------------------------------------
# CHAT HISTORY (fără container gol)
# --------------------------------------
if st.session_state["messages"]:
    st.markdown('<div class="chat-container">', unsafe_allow_html=True)

    for msg in st.session_state["messages"]:
        if msg["role"] == "user":
            st.markdown('<div class="user-label">You</div>', unsafe_allow_html=True)
            st.markdown(
                f'<div class="user-msg">{msg["content"]}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown('<div class="bot-label">AI Chatbot</div>', unsafe_allow_html=True)
            st.markdown(
                f'<div class="bot-msg">{msg["content"]}</div>',
                unsafe_allow_html=True,
            )

            # aici poți adăuga tabele, SQL, PDF etc.
            if msg.get("data"):
                df = pd.DataFrame(msg["data"])
                st.dataframe(df, use_container_width=True)

    st.markdown("</div>", unsafe_allow_html=True)  # </div class="chat-container">


# --------------------------------------
# INPUT SECTION (FORM = ENTER MERGE)
# --------------------------------------
#st.markdown('<div class="input-container">', unsafe_allow_html=True)

with st.form(key="chat_form", clear_on_submit=True):
    user_query = st.text_input(
        "input_label",              # label tehnic, ascuns din CSS
        placeholder="Ask anything...",
        label_visibility="collapsed",
        key="chat_input",
    )

    col1, col2, col3 = st.columns([4, 1, 4])
    with col2:
        submitted = st.form_submit_button("Send", use_container_width=True)

# st.markdown("</div>", unsafe_allow_html=True)  # </div class="input-container">
# st.markdown("</div>", unsafe_allow_html=True)  # </div sau </div class="has-messages">


# --------------------------------------
# HANDLE SEND
# --------------------------------------
if submitted and user_query:
    # user message
    st.session_state["messages"].append(
        {"role": "user", "content": user_query}
    )

    # agent processing
    with st.spinner("Thinking..."):
        result = agent_chain(agent, user_query)

    # assistant message
    if not result["success"]:
        st.session_state["messages"].append(
            {
                "role": "assistant",
                "content": result.get(
                    "friendly_message", "Something went wrong."
                ),
                "sql_query": result.get("sql_query"),
                "data": None,
                "columns": None,
                "id": len(st.session_state["messages"]),
            }
        )
    else:
        st.session_state["messages"].append(
            {
                "role": "assistant",
                "content": result.get(
                    "friendly_message", "Here are the results."
                ),
                "sql_query": result.get("sql_query"),
                "data": result.get("raw_result"),
                "columns": result.get("columns"),
                "id": len(st.session_state["messages"]),
            }
        )

    st.rerun()
