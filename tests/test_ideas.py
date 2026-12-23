"""Future updates (D29): a list of ideas for the next version, kept in Settings."""

I = "/api/v1/ideas"


def test_add_edit_tick_and_delete_ideas(client):
    assert client.get(I).json() == []
    a = client.post(I, json={"text": "  Dark widget background option  "}).json()
    b = client.post(I, json={"text": "Weekly summary"}).json()
    assert a["text"] == "Dark widget background option" and a["done"] is False
    client.patch(f"{I}/{a['id']}", json={"done": True})
    assert [(x["text"], x["done"]) for x in client.get(I).json()] == [
        ("Weekly summary", False), ("Dark widget background option", True)]  # Open ones first.
    assert client.patch(f"{I}/{b['id']}", json={"text": "Weekly summary on Sundays"}).json()["text"] == "Weekly summary on Sundays"
    assert client.delete(f"{I}/{b['id']}").status_code == 204
    assert [x["id"] for x in client.get(I).json()] == [a["id"]]


def test_ideas_are_checked(client):
    assert client.post(I, json={"text": "   "}).status_code == 422
    assert client.post(I, json={"text": "x" * 501}).status_code == 422
    assert client.patch(f"{I}/99", json={"done": True}).status_code == 404
    assert client.delete(f"{I}/99").status_code == 404
    assert client.get(I, headers={"Authorization": "Bearer wrong"}).status_code == 401
