#include <iostream>
#include <iomanip>
#include <cstdlib>
#include <cstring>
#include <sstream>
#include <fstream>

using namespace std;

void getCNFinfo(int k);
void getBMCinfo(int k);
void getSATinfo(int k);

size_t nrVars, nrClauses;
double bmcTimeTotal, bmcMemoryTotal;
double miniSatTimeTotal, miniSatMemoryTotal;

string name;

int main(int argc, char* argv[])
{
    if (argc < 5) {
        cerr << "Usage: " << argv[0] << " name k0 k LL nrProc\n";
        return 1;
    }
    name = argv[1];
    int k0 = atoi(argv[2]), k = atoi(argv[3]), LL = atoi(argv[4]);
    int n = atoi(argv[5]);
    miniSatTimeTotal = miniSatMemoryTotal = 0.0;
    bmcTimeTotal = bmcMemoryTotal = 0.0;
    for (int j = k0; j <= k ; ++j) {
        getCNFinfo(j);
        getBMCinfo(j);
        getSATinfo(j);
    }
    cout << fixed << showpoint << setprecision(2);
    cout << setw(4) << n;
    cout << setw(4) << k;
    cout << setw(4) << LL;
    cout << setw(10) << nrVars;
    cout << setw(10) << nrClauses;
    cout << setw(10) << bmcTimeTotal;
    cout << setw(10) << bmcMemoryTotal;
    cout << setw(10) << miniSatTimeTotal;
    cout << setw(10) << miniSatMemoryTotal;
    cout << setw(10) << bmcTimeTotal + miniSatTimeTotal;
    cout << setw(10) << max(bmcMemoryTotal, miniSatMemoryTotal);
    cout << endl;
}

void readLine(ifstream& inFile, string& line)
{
    do {
        getline(inFile, line);
    } while (line == "");
}

void getCNFinfo(int k)
{
    ostringstream oss;
    oss << name << "-k" << k;
    char fName[128];
    strcpy(fName, oss.str().c_str());
    strcat(fName, ".pcnf");
    ifstream inFile(fName);
    if (!inFile) {
        cout << "Nie mogę otworzyć pliku " << fName << endl;
        return;
    }
    string line;
    readLine(inFile, line);
    inFile.close();
    istringstream iss(line);
    string s;
    iss >> s;
    iss >> s;
    iss >> nrVars >> nrClauses;
}

void getBMCinfo(int k)
{
    ostringstream oss;
    oss << name << "-bmc-k" << k;
    char fName[128];
    strcpy(fName, oss.str().c_str());
    strcat(fName, ".log");
    ifstream inFile(fName);
    if (!inFile) {
        cout << "Nie mogę otworzyć pliku " << fName << endl;
        return;
    }
    string line;
    readLine(inFile, line);
    inFile.close();
    double a, b, bmcTime, bmcMemory;
    istringstream iss(line);
    iss >> a >> b >> bmcMemory;
    bmcMemory /= 1024.0;
    bmcTime = a + b;
    bmcTimeTotal += bmcTime;
    bmcMemoryTotal = max(bmcMemory, bmcMemoryTotal);
}

void getSATinfo(int k)
{
    ostringstream oss;
    oss << name << "-sat-k" << k;
    char fName[128];
    strcpy(fName, oss.str().c_str());
    strcat(fName, ".log");
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Nie mogę otworzyć pliku " << fName << endl;
        return;
    }
    string line;
    // readLine(inFile, line); // potrzebne dla cryptomonisat i picosat
    readLine(inFile, line);
    inFile.close();
    double a, b, miniSatTime, miniSatMemory;
    istringstream iss(line);
    iss >> a >> b >> miniSatMemory;
    miniSatTime = a + b;
    miniSatMemory /= 1024.0;
    miniSatTimeTotal += miniSatTime;
    miniSatMemoryTotal = max(miniSatMemory, miniSatMemoryTotal);
}


