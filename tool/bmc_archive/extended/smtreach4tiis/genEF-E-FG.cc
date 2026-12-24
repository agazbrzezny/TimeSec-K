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
    oss << "efefg-" << n << ".ectls";
    char fileName[32];
    strcpy(fileName, oss.str().c_str());
    ofstream f(fileName);
    f << "EF(";
    for (int i = 1; i <= n - 3; i += 2) {
        f << "p" << 6 * (i - 1) + 3 << " & ";
    }
    for (int i = 1; i <= n - 3; i += 2) {
        f << "E(";
        f << "Fp" << 6 * (i - 1) + 4 << " & "
          << "G~p" << 6 * (i - 1) + 5
          << ")";
        if (i + 2 <= n - 3) {
            f << " & ";
        }
    }
    f << ")" << endl << "end" << endl;
    f.close();
}

