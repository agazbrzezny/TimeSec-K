#include <cstdlib>
#include <sstream>
#include <iostream>
#include <fstream>
#include <cstring>

using namespace std;

void genFormula(int n);

int main(int argc, char* argv[])
{
    if (argc != 2) {
        cerr << "Usage : genphilosophers nrOfComponents\n";
        return 1;
    }
    int n = atoi(argv[1]); // ilość filozofów
    genFormula(n);
}

void genFormula(int n)
{
    ostringstream oss;
    oss << "efeg-" << n << ".ectls";
    char fileName[32];
    strcpy(fileName, oss.str().c_str());
    ofstream f(fileName);
    for (int j = 0; j < n; ++j) {
        f << "E(F(p" << (6 * j) + 3 << " & E(G~p" << (6 * j) + 4 << ")))";
        if (j < n - 1) {
            f << " & ";
        }
    }
    f << endl << "end" << endl;
    f.close();
}

