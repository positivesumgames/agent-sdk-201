"""Check the installed SDK signatures without a network connection or credentials."""
import inspect
from langfuse import Evaluation, Langfuse
from review import dataset

assert Evaluation(name="correct",value=1.0).value == 1.0
for name, args in [
    ("create_dataset",dict(name="test",description="test")),
    ("get_dataset",dict(name="test")),
    ("create_dataset_item",dict(dataset_name="test",**dataset()[0])),
    ("start_as_current_observation",dict(name="test",as_type="span",input={})),
    ("flush",{}),("auth_check",{})
]:
    inspect.signature(getattr(Langfuse,name)).bind(None,**args)
print("Langfuse client signatures match the workshop.")
