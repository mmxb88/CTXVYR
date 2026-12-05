import os,sys
from setuptools.build_meta import build_wheel
os.environ['SOURCE_DATE_EPOCH']='1796472000'
print(build_wheel(sys.argv[1]))
