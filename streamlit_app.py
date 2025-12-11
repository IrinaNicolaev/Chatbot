# streamlit_app.py
import pandas as pd
import streamlit as st

from db_connection import create_engine_from_env, test_connection
from agents import SQLAgentSystem, agent_chain
from pdf_exporter import table_to_pdf_bytes


st.set_page_config(
    page_title="Operational Portal - AI Chatbot",
    layout="wide",
)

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
        /* ROW CHAT + ICON */
    .chat-row {
        display: flex;
        align-items: center
       
    }

    .bot-row {
        justify-content: flex-start;
    }

    .user-row {
        justify-content: flex-end;
    }

    .chat-icon {
        display: flex;
        align-items: center;
        justify-content: center;
        margin: 0 6px;
    }

    .chat-msg {
        max-width: 80%;
    }

    .user-row .chat-msg {
        order: 1;
    }
    .user-row .chat-icon {
        order: 2;
    }

    .bot-row .chat-icon {
        order: 1;
    }
    .bot-row .chat-msg {
        order: 2;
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
    [data-testid="stChatInput"] {
    border: 2px solid #5aa020 !important;
    border-radius: 28px !important;
}

[data-testid="stChatInput"]:focus-within {
    border: 2px solid #5aa020 !important;
    box-shadow: 0 0 0 3px rgba(90,160,32,0.15) !important;
}

[data-testid="stChatInput"] textarea {
    border: none !important;
    outline: none !important;
}
[data-testid="stChatInput"] * {
    border-color: #5aa020 !important;
}

[data-testid="stChatInput"] textarea {
    caret-color: #5aa020 !important;
}
    </style>
    """,
    unsafe_allow_html=True,
)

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

if st.session_state["messages"]:
    for msg in st.session_state["messages"]:
        if msg["role"] == "user":
            st.markdown(
                f'''
                <div class="chat-row user-row">
                    <div class="chat-msg user-msg">{msg["content"]}</div>
                    <div class="chat-icon">
                        <svg width="22" height="22" viewBox="0 0 16 16" fill="#1565c0" xmlns="http://www.w3.org/2000/svg">
                        <path d="M8 7C9.65685 7 11 5.65685 11 4C11 2.34315 9.65685 1 8 1C6.34315 1 5 2.34315 5 4C5 5.65685 6.34315 7 8 7Z" />
                        <path d="M14 12C14 10.3431 12.6569 9 11 9H5C3.34315 9 2 10.3431 2 12V15H14V12Z" />
                        </svg>
                    </div>
                </div>
                ''',
                unsafe_allow_html=True,
            )
        else:
            # Mesaj BOT + icon
            st.markdown(
                f'''
                <div class="chat-row bot-row">
                    <div class="chat-icon">
                        <svg width="22" height="22" viewBox="0 0 16 16" fill="#5aa020" xmlns="http://www.w3.org/2000/svg">
                        <path fill-rule="evenodd" clip-rule="evenodd"
                                d="M8.48 4h4l.5.5v2.03h.52l.5.5V8l-.5.5h-.52v3l-.5.5H9.36l-2.5 2.76L6 14.4V12H3.5l-.5-.64V8.5h-.5L2 8v-.97l.5-.5H3V4.36L3.53 4h4V2.86A1 1 0 0 1 7 2a1 1 0 0 1 2 0 1 1 0 0 1-.52.83V4zM12 8V5H4v5.86l2.5.14H7v2.19l1.8-2.04.35-.15H12V8zm-2.12.51a2.71 2.71 0 0 1-1.37.74v-.01a2.71 2.71 0 0 1-2.42-.74l-.7.71c.34.34.745.608 1.19.79.45.188.932.286 1.42.29a3.7 3.7 0 0 0 2.58-1.07l-.7-.71zM6.49 6.5h-1v1h1v-1zm3 0h1v1h-1v-1z" />
                        </svg>
                    </div>
                    <div class="chat-msg bot-msg">{msg["content"]}</div>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            if msg.get("sql_query"):
                with st.expander("🔍 Generated SQL for this answer"):
                    st.code(msg["sql_query"], language="sql")

            # aici poți adăuga tabele, SQL, PDF etc.
            if msg.get("data"):
                df = pd.DataFrame(msg["data"])
                st.dataframe(df, use_container_width=True)

                            # PDF export
                pdf_bytes = table_to_pdf_bytes(df)
                st.download_button(
                    label="📥 Download PDF",
                    data=pdf_bytes,
                    file_name="query_results.pdf",
                    mime="application/pdf",
                    key=f"pdf_{msg['id']}",
                )


user_query = st.chat_input("Ask anything...")

if user_query:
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
