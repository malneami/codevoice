from src.persistence import Base, CodeSessionRepository


if __name__ == "__main__":
    repository = CodeSessionRepository()
    Base.metadata.create_all(repository.engine)
    repository.seed_role_templates()
    print("migration_complete=true")
