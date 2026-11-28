from fastapi import Body


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_unexpected_error_hides_internal_details(app, client):
    @app.get("/boom")
    def boom():
        raise RuntimeError("database password is hunter2")

    response = client.get("/boom")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "hunter2" not in response.text
    assert "Traceback" not in response.text


def test_validation_error_does_not_echo_submitted_values(app, client):
    @app.post("/echo")
    def echo(age: int = Body(embed=True)):
        return {"age": age}

    response = client.post("/echo", json={"age": "Synthetic Patient Name"})

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"][0]["field"] == "body.age"
    assert "Synthetic Patient Name" not in response.text
