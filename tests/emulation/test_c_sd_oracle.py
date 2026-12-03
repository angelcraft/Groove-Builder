import tempfile
import unittest
from pathlib import Path
from c_sd_oracle import validate, DIRECTORIES, LOG

class Policy(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for directory in DIRECTORIES:
            (self.root/directory.removeprefix("ht3sd:/")).mkdir(parents=True,exist_ok=True)
        self.results=[("mapInit", p, 0x402) for p in sorted(DIRECTORIES)]
        self.ops=[(p,"mkdir",path) for p,path,r in self.results]

    def test_initialization_and_exact_log(self):
        validate(self.ops+[("ctor","write",LOG)],self.results,self.root)

    def test_saved_files_even_if_removed_are_rejected(self):
        for op in ("create","write","rename","delete"):
            with self.subTest(op=op),self.assertRaises(AssertionError):
                validate(self.ops+[("tick",op,"ht3sd:/groove-diag/save/result.json")],
                         self.results,self.root)

    def test_bad_result_phase_path_and_missing_result(self):
        for result in (("mapInit","ht3sd:/groove-diag/save",0x202),
                       ("tick","ht3sd:/groove-diag/save",0),
                       ("mapInit","ht3sd:/groove-diag/other",0)):
            with self.subTest(result=result),self.assertRaises(AssertionError):
                validate([(result[0],"mkdir",result[1])],[result],self.root)
        with self.assertRaises(AssertionError):
            validate(self.ops,[],self.root)

    def test_nonempty_save_and_unexpected_log_operation(self):
        p=self.root/"groove-diag/save/file"
        p.touch()
        with self.assertRaises(AssertionError):
            validate(self.ops,self.results,self.root)
        p.unlink()
        for op,path in (("delete",LOG),("write",LOG+".other"),("rename",LOG)):
            with self.subTest(op=op,path=path),self.assertRaises(AssertionError):
                validate(self.ops+[("tick",op,path)],self.results,self.root)

if __name__=="__main__":
    unittest.main()
