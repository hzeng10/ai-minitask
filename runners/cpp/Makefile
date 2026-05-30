CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -pthread -Wall -Wextra -Wno-unused-parameter
# gcc < 9 / clang < 9 split <filesystem> into a separate library. The flag
# is silently ignored by newer toolchains, so always passing it is safe.
LDFLAGS  ?= -lstdc++fs

runner: runner.cpp
	$(CXX) $(CXXFLAGS) runner.cpp -o runner $(LDFLAGS) 2>/dev/null || \
	$(CXX) $(CXXFLAGS) runner.cpp -o runner

clean:
	rm -f runner runner.exe *.o

.PHONY: clean
