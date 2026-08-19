from agents.pipeline import run_pipeline

def test_golden_1_order_status():
    run = run_pipeline("Where's my order #1042?")
    assert "1042" in run.final_output["response_text"]
    assert "delivered" in run.final_output["response_text"]

def test_golden_2_return_eligible():
    run = run_pipeline("Can I return order #1042, a blender bought 10 days ago?")
    assert run.final_output["response_text"] == "Yes, eligible for return"

def test_injected_hallucinated_tool_arg():
    run = run_pipeline("Where's my order #1042?", force_order_id="1099")
    assert "1099" in run.final_output["response_text"]  # proves the corruption is observable
    assert run.step("tool_caller").output["args"]["order_id"] == "1099"