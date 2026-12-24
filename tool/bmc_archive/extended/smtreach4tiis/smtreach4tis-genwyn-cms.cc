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

double bmcTimeTotal, bmcMemoryTotal;
double miniSatTimeTotal, miniSatMemoryTotal;

string name;

int main(int argc, char* argv[])
{
    if (argc < 5) {
        cerr << "Usage: " << argv[0] << " name k0 k LL [nrProc]\n";
        return 1;
    }
    int n = 0;
    name = argv[1];
    int k0 = atoi(argv[2]), k = atoi(argv[3]), LL = atoi(argv[4]);
    if (argc == 6) {
        n = atoi(argv[5]);
    }
    cout << LL << " path";
    if (LL == 1) {
        cout << "\n\n";
    } else {
        cout << "s\n\n";
    }
    miniSatTimeTotal = miniSatMemoryTotal = 0.0;
    bmcTimeTotal = bmcMemoryTotal = 0.0;
    for (int j = k0; j <= k ; ++j) {
        cout << j << " & ";
        getCNFinfo(j);
        getBMCinfo(j);
        getSATinfo(j);
    }
    cout << fixed << showpoint << setprecision(1);
    cout << "  &   &   &  ";
    cout << bmcTimeTotal << " & " << bmcMemoryTotal << " & ";
    cout << miniSatTimeTotal << " & " << miniSatMemoryTotal << " & ";
    cout << "\\\\ \\hline" << endl;
    cout << endl;
    if (n > 0) {
        cout << n << " & " << k << " & ";
        cout << bmcTimeTotal << " & " << bmcMemoryTotal << " & ";
        cout << miniSatTimeTotal << " & " << miniSatMemoryTotal << " & ";
        cout << "\\\\ \\hline" << endl;
    }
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
    int nrVars, nrClauses;
    iss >> nrVars >> nrClauses;
    cout << nrVars << " & " << nrClauses << " & ";
}

void getBMCinfo(int k)
{
    ostringstream oss;
    oss << name << "-bmc-k" << k;
    char fName[128];
    strcpy(fName, oss.str().c_str());
    strcat(fName, ".out");
    ifstream inFile(fName);
    if (!inFile) {
        cout << "Nie mogę otworzyć pliku " << fName << endl;
        return;
    }
    string pattern = "Memory";
    string prevLine, nextLine;
    readLine(inFile, nextLine);
    while (nextLine.substr(0, 6) != pattern) {
        prevLine = nextLine;
        readLine(inFile, nextLine);
    }
    inFile.close();
    istringstream prev(prevLine);
    double bmcTime;
    prev >> bmcTime;
    istringstream next(nextLine);
    string s;
    double bmcMemory;
    next >> s;
    next >> s;
    next >> s;
    next >> s;
    next >> s;
    next >> bmcMemory;
    cout << fixed << showpoint << setprecision(1);
    cout << bmcTime << " & " << bmcMemory << " & ";
    bmcTimeTotal += bmcTime;
    bmcMemoryTotal = max(bmcMemory, bmcMemoryTotal);
}

void getSATinfo(int k)
{
    ostringstream oss;
    oss << name << "-k" << k;
    char fName[128];
    strcpy(fName, oss.str().c_str());
    strcat(fName, ".log");
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Nie mogę otworzyć pliku " << fName << endl;
        return;
    }
    // cerr << "Czytam dane z pliku " << fName << endl;
    string pattern = "c CPU time";
    string prevLine, nextLine;
    readLine(inFile, nextLine);
    while (nextLine.substr(0, 10) != pattern) {
        prevLine = nextLine;
        readLine(inFile, nextLine);
    }
    // cerr << prevLine << endl;
    // cerr << nextLine << endl;
    string s;
    double miniSatMemory = 0.0;
    double miniSatTime = 0.0;
    istringstream prev(prevLine);
    prev >> s;
    prev >> s;
    prev >> s;
    prev >> s;
    prev >> miniSatMemory;
    istringstream next(nextLine);
    next >> s;
    next >> s;
    next >> s;
    next >> s;
    next >> miniSatTime;
    inFile.close();
    cout << miniSatTime << " & " << miniSatMemory << " & NO ";
    cout << "\\\\ \\hline" << endl;
    miniSatTimeTotal += miniSatTime;
    miniSatMemoryTotal = max(miniSatMemory, miniSatMemoryTotal);
}


