CC = g++
CFLAGS = -O2 -Wall -Wextra -pedantic
#CXXFLAGS = -std=c++17 -O2 -Wall -Wextra -Wpedantic -Wconversion
CXXFLAGS = -std=c++23 -g -Wall -Wextra -Wpedantic -Wconversion -isystem /opt/homebrew/include

#LDFLAGS = -static
LDFLAGS = -L/opt/homebrew/lib -lboost_filesystem


objects = smtreach4tis.o getcopyright.o utils.o boolform.o arithexp.o \
		  variables.o efoform.o efogrammar.o location.o globloc.o \
		  options.o delta.o clock.o action.o globact.o interval.o \
		  clockval.o ntamodel.o symstate.o efotran.o

smtreach4tis : $(objects)

smtreach4tis-recwit-minisat: smtreach4tis-recwit-minisat.o getcopyright.o utils.o

smtreach4tis-recwit-cms: smtreach4tis-recwit-cms.o getcopyright.o utils.o

smtreach4tis-genwyn-minisat: smtreach4tis-genwyn-minisat.o

smtreach4tis-genwyn-cms: smtreach4tis-genwyn-cms.o

smtreach4tis-genheader4gnuplot: smtreach4tis-genheader4gnuplot.o

smtreach4tis-genwyn4gnuplot: smtreach4tis-genwyn4gnuplot.o

smtreach4tis-genwyn4latex.o: smtreach4tis-genwyn4latex.cc

smtreach4tis-yices-genwyn4gnuplot: smtreach4tis-yices-genwyn4gnuplot.o

testefo : testefo.o boolform.o efoform.o efogrammar.o getcopyright.o

testgmcr: testgmcr.o getcopyright.o

recwit-rsat: recwit-rsat.o boolform.o boolformvect.o biguint.o

analyze:
	clang++ --analyze $(CXXFLAGS) *.cc *.h

include makefile.dep

.PHONY:	clean

clean: 
	rm -f $(objects)

