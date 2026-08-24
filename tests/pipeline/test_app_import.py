def test_app_imports_with_both_local_workers() -> None:
    from subit.main import app

    assert app.title == "Subit"
