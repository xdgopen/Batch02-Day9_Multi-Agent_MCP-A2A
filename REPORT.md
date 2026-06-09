# Báo cáo Codelab Multi-Agent MCP/A2A

## Tổng Quan

Đã thực hiện các yêu cầu trong `CODELAB.md` trên codebase hiện tại và cập nhật các phần từ Stage 1 đến Stage 5. Các file Python đã được kiểm tra syntax bằng virtualenv có sẵn trong repo.

Lưu ý môi trường:
- Lệnh `uv run python stages/stage_1_direct_llm/main.py` hiện chưa chạy được vì shell báo `uv: command not found`.
- Khi chạy bằng `.venv/bin/python stages/stage_1_direct_llm/main.py`, chương trình khởi động được nhưng dừng tại lỗi thiếu `OPENAI_API_KEY`.
- `common/llm.py` đã được chuyển sang OpenAI/ChatGPT, nên file `.env` cần có `OPENAI_API_KEY`.

## Phần 1 - Direct LLM Calling

### Trả lời phần đọc code

1. LLM được khởi tạo qua hàm `get_llm()` trong `common/llm.py`. Hàm này tạo `ChatOpenAI` với model lấy từ `OPENAI_MODEL`, mặc định là `gpt-4o-mini`, API key từ `OPENAI_API_KEY`, và `temperature=0.3`.
2. Message gửi đến LLM là một danh sách gồm `SystemMessage` và `HumanMessage`.
3. `SystemMessage` dùng để đặt vai trò, phong cách và giới hạn trả lời cho model; `HumanMessage` chứa câu hỏi thực tế của người dùng.

### Bài tập đã làm

- Đã đổi biến `QUESTION` trong `stages/stage_1_direct_llm/main.py` thành câu hỏi pháp lý tiếng Việt về chấm dứt hợp đồng lao động.
- Đã thêm `temperature=0.3` vào hàm `get_llm()` trong `common/llm.py`.

## Phần 2 - LLM + RAG & Tools

### Trả lời phần phân tích code

1. Decorator `@tool` được dùng cho các hàm tool như `search_legal_database`, `calculate_damages`, và tool mới `check_statute_of_limitations`.
2. `LEGAL_KNOWLEDGE` là một danh sách các dictionary. Mỗi entry có `id`, `keywords`, và `text`; tool search tính độ trùng giữa từ trong query và `keywords` để lấy kết quả phù hợp.
3. LLM được bind với tools bằng `llm.bind_tools(TOOLS)`.

### Bài tập đã làm

- Đã thêm entry `labor_law` vào knowledge base, nội dung về Bộ luật Lao động Việt Nam 2019.
- Đã tạo tool `check_statute_of_limitations(case_type: str)`.
- Đã thêm tool mới vào danh sách `TOOLS`.

## Phần 3 - Single Agent Với ReAct

### Trả lời phần đọc code

1. `create_react_agent()` nằm trong `stages/stage_3_single_agent/main.py`, dùng để tạo agent từ LLM, tools và system prompt.
2. So với Stage 2, Stage 3 không cần tự viết manual tool-call loop; agent tự thực hiện vòng lặp Think/Act/Observe.
3. Code hiện dùng `graph.astream(...)` để stream các update thay vì chỉ gọi `invoke()` một lần, giúp in ra từng bước tool call và observation.

### Bài tập đã làm

- Đã thêm tool `search_case_law(keywords: str)`.
- Đã thêm tool này vào danh sách `TOOLS`.
- Đã đổi câu hỏi test sang tình huống breach of contract để phù hợp với tool tra cứu án lệ.
- Phiên bản LangGraph hiện tại không hỗ trợ tham số `verbose=True` cho `create_react_agent()`, nên đã dùng `debug=True`, là tham số hợp lệ để bật debug trace.

## Phần 4 - Multi-Agent In-Process

### Trả lời phần phân tích kiến trúc

1. Shared state được định nghĩa bằng `class LegalState(TypedDict)`.
2. Các agent/node chính gồm `analyze_law`, `call_tax_specialist`, `call_compliance_specialist`, `call_privacy_specialist`, và `aggregate`.
3. `Send()` API được dùng trong `route_to_specialists()` để dispatch các specialist node song song.
4. Graph được xây dựng bằng `StateGraph`, `graph.add_node()`, `graph.add_edge()`, và `graph.add_conditional_edges()`.

### Bài tập đã làm

- Đã thêm privacy agent dưới dạng node `call_privacy_specialist`, chuyên về GDPR và data privacy.
- Đã thêm field `needs_privacy` và `privacy_result` vào shared state.
- Đã thêm node privacy vào graph và kết nối node này với `aggregate`.
- Đã implement conditional routing theo keyword:
  - Tax: `tax`, `irs`, `thuế`
  - Compliance: `compliance`, `sec`, `regulation`
  - Privacy: `data`, `privacy`, `gdpr`, `dữ liệu`

## Phần 5 - Distributed A2A System

### Luồng request

```mermaid
sequenceDiagram
    participant User as Người dùng
    participant Customer as Customer Agent :10100
    participant Registry as Registry :10000
    participant Law as Law Agent :10101
    participant Tax as Tax Agent :10102
    participant Compliance as Compliance Agent :10103

    User->>Customer: Gửi câu hỏi pháp lý
    Customer->>Registry: Discover legal_question
    Registry-->>Customer: Trả endpoint Law Agent
    Customer->>Law: Delegate qua A2A kèm trace_id/context_id
    Law->>Law: analyze_law + check_routing
    Law->>Registry: Discover tax_question
    Registry-->>Law: Trả endpoint Tax Agent
    Law->>Registry: Discover compliance_question
    Registry-->>Law: Trả endpoint Compliance Agent
    par Gọi specialist song song
        Law->>Tax: Delegate phân tích thuế
        Tax-->>Law: Kết quả phân tích thuế
    and
        Law->>Compliance: Delegate phân tích compliance
        Compliance-->>Law: Kết quả phân tích compliance
    end
    Law->>Law: aggregate
    Law-->>Customer: Câu trả lời pháp lý tổng hợp
    Customer-->>User: Trả response
```

### Dynamic discovery

Nếu Tax Agent bị dừng, `law_agent/graph.py` sẽ fail ở bước `discover("tax_question")` hoặc khi gửi request A2A đến endpoint của Tax Agent. Code đã bắt exception trong `call_tax()` và trả về section:

```text
[Tax analysis unavailable: ...]
```

Nhờ vậy hệ thống vẫn có thể aggregate các phần còn lại thay vì crash toàn bộ request.

### Modify agent behavior

Đã sửa `tax_agent/graph.py` để Tax Agent trả lời ngắn gọn hơn:

- Dùng bullet ngắn.
- Tránh lặp lại thông tin đã có trong câu hỏi.
- Giới hạn khoảng 150 từ nếu người dùng không yêu cầu chi tiết hơn.

## Phần 6 - Câu Hỏi Ôn Tập

1. Nên dùng single agent khi bài toán có phạm vi hẹp, ít domain, flow đơn giản, không cần xử lý song song hoặc scale từng phần độc lập. Nên dùng multi-agent khi cần chuyên môn hóa theo domain, chia nhỏ trách nhiệm, hoặc chạy song song.
2. A2A có lợi hơn REST/gRPC thông thường ở chỗ nó chuẩn hóa agent card, discovery, message/task semantics, context propagation và delegation flow giữa các agent. REST/gRPC chủ yếu là kiểu giao tiếp API, còn A2A mô tả cách agent công bố năng lực và phối hợp với nhau.
3. Có thể ngăn infinite delegation loops bằng `delegation_depth`, max depth, trace/context id, allowlist capability, timeout, và rule không delegate ngược lại agent đã gọi trước đó.
4. Registry cần cho dynamic discovery và loose coupling. Có thể hardcode URLs trong demo nhỏ, nhưng trong production sẽ khó maintain, khó scale, khó failover và khó thay đổi deployment.

## Bài Tập Cộng Điểm

Chưa đo được latency end-to-end vì môi trường hiện tại thiếu `uv` trên `PATH` và `.env` chưa có `OPENAI_API_KEY` cho provider OpenAI.

Phương án giảm latency để demo sau khi có API key:

1. Giảm số lần gọi LLM trong router bằng keyword routing cho các trường hợp rõ ràng.
2. Chạy Tax Agent và Compliance Agent song song, giống Stage 4/5 đã làm với `Send`.
3. Rút gọn prompt và giới hạn output của specialist agents.
4. Cache kết quả `discover()` từ Registry trong thời gian ngắn.
5. Nếu chấp nhận trade-off, dùng model nhanh hơn cho routing và aggregation.

## Kiểm Tra Đã Chạy

```bash
.venv/bin/python -m py_compile common/llm.py stages/stage_1_direct_llm/main.py stages/stage_2_rag_tools/main.py stages/stage_3_single_agent/main.py stages/stage_4_milti_agent/main.py tax_agent/graph.py
```

Kết quả: pass.

```bash
uv run python stages/stage_1_direct_llm/main.py
```

Kết quả: fail do `uv: command not found`.

```bash
.venv/bin/python stages/stage_1_direct_llm/main.py
```

Kết quả: chương trình start thành công, sau đó fail có chủ đích:

```text
RuntimeError: Missing OPENAI_API_KEY. Add it to your .env file before calling the LLM.
```
