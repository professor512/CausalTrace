from api.config.llm_client import client
for m in client.models.list():
    print(m.name)
