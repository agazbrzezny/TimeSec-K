#ifndef EFOGRAMMAR_H
#define EFOGRAMMAR_H

#include <string>
#include <climits>

size_t const INF = ULONG_MAX;

using std::string;

string efo2onp(string const& str);

string propform2onp(string const& str);

void testefo();

#endif

