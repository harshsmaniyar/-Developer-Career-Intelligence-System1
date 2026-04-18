from database import engine
import models

print("Building the database vault...")
models.Base.metadata.create_all(bind=engine)
print("SUCCESS: Tables created!")