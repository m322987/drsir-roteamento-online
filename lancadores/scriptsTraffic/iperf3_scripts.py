import xml.etree.ElementTree as ET
import sys
import re
import os
from sys import argv
import statistics

# pathTM = "/local1/danielac/Dropbox/MestradoUNICAMP/Pesquisa/Geant2/Etapa1/traffic-matrices-anonymized-v2/traffic-matrices2/"
# pathTM = "/local1/danielac/Dropbox/MestradoUNICAMP/Pesquisa/Geant2/Etapa1/traffic-matrices-anonymized-v2/traffic-matrices2_17_sorted/"
pathTM = "/home/controlador/ryu/ryu/app/Etapa1/traffic-matrices-anonymized-v2/traffic-matrices2_16_sorted/"

matrixFiles = os.listdir(pathTM)
# print(len(matrixFiles))

# sys.exit()
mean_loads_list = []
total_load_list = []
for name in sorted(matrixFiles):
    a = sorted(matrixFiles)
    na = str(a[0])

    #FOR CREATING FOLDERS PER TRAFFIC MATRIX
    for i in range(len(matrixFiles)):
        nameTM = name[0:24]
    if not os.path.exists(nameTM):
        os.mkdir(nameTM)
    # if not os.path.exists("Servers"):
    #     os.mkdir("Servers")
    # time.sleep(1)
    
    #READ FILE 
    inputfile = pathTM+name
    xml_tree    = ET.parse(inputfile)


    #GET ALL ELEMENTS THAT ARE PARENTS OF ELEMENTS NEEDED LATER ON
    root_element    = xml_tree.getroot() 
    TM_element      = root_element.find('IntraTM')
    Sources_index   = TM_element.findall('src') #Get subtree of each source

    print("***********Reading:", name,"******************")
    nodes_amount = len(Sources_index)
    sources = [0.0] * nodes_amount #Initialize sources list length (for 23 nodes of topology)

    #In this way, there is a matriz where the rows indexes indicate the source node and its columns
    #contain pairs of (destination, throughput)
    # for s in Sources_index:
    #     dest = []
    #     for i in s.findall('dst'): #id dests for each source
    #         temp = [i.attrib['id'],i.text]
    #         dest.append(temp) #value btw src - dst
    #     sources[int(s.attrib['id'])-1] = dest #id sources

    #Save throughput where each pair (row, column) indicate (source-1, destination-1)
    #Remember that lists work from 0....n positions
    dst_amounts = [0] * nodes_amount
    for s in Sources_index:
        dest = [0.0] * nodes_amount
        for i in s.findall('dst'): #id dests for each source
            dst_amounts[int(s.attrib['id']) - 1] = len(s.findall('dst')) # para saber cuantos dst tiene cada src
            dest[int(i.attrib['id']) - 1] = float(i.text) #value btw src - dst
        sources[int(s.attrib['id']) - 1] = dest #id sources

    # for i in range(len(sources)): #Print the whole matrix
    #     print(sources[i])
    # print("#########################")
    # print(sources[11][11]) #Access to thorughput between nodes (12,18)
    #--------------------FLOWS--------------------------
#aquiiiiiiiiiiiiiiiiii
    # FOR CREATING FOLDERS PER NODE
    for i in range(len(sources)):
        a = i+1
        nameNode = str(nameTM)+'/Clients'
        if not os.path.exists(nameNode):
                os.mkdir(nameNode)
                print("Folder created:", nameNode )

    for i in range(len(sources)):
        a = i+1
        nameNode = str(nameTM)+'/Servers'
        if not os.path.exists(nameNode):
                os.mkdir(nameNode)
                print("Folder created:", nameNode )
    # print("******Leaving:", name, "******************")

    # for i in range(len(sources)):
    #     a = i+1
    

    # Default parameters
    time_duration = 30
    port = 5201
    ip_dest = "10.0.0.1"
    throughput = 0.0 #take it in kbps from TM

    # Obtain parameters from arguments
    error = False
    for arg in sys.argv[1:]:
        option = arg.split("=")
        if (option[0] == int("--time")):
            time_duration = option[1]
        # elif (option[0] == "--ip_dest"):
        #     ip_dest = option[1]
        # elif (option[0] == "--port"):
        #     port = int(option[1])
        else:
            print ("Option %s is not valid" % option[0])
            error = True

    #UDP with time = 10s
    #   -c: ip_destination
    #   -b: throughput in k,m or g (Kbps, Mbps or Gbps)
    #   -t: time in seconds

    #SERVER SIDE 
    # iperf3 -s

    #CLIENT SIDE with iperf3
    # iperf3 -c <ip_dest> -u -p <port> -b <throughput> -t <duration> -V -J 

    #As we do not consider throughput in the same node, when src=dest the thro = 0
    for src in range(len(sources)):
        for dst in range(len(sources)):
            if src == dst and sources[src][dst] != 0.0:
                sources[src][dst] = 0.0
                dst_amounts[src] -= 1

    # #FOR CREATING FOLDERS PER NODE
    # for i in range(len(sources)):
    #     a = i+1
    #     if not os.path.exists('scripts_node_'+str(a)):
    #         os.mkdir("scripts_node_"+str(a))

    for src in range(len(sources)):
        src_ = src+1
        #SCRIPT WITH COMMANDS FOR GENERATE TRAFFIC
        if src_ > 9:
            fileClient = open(str(nameTM)+"/Clients/client_{0}.sh".format(str(src_)), 'w')
        else:
            fileClient = open(str(nameTM)+"/Clients/client_0{0}.sh".format(str(src_)), 'w')
        outputstring_a1 = ''' #!/bin/bash \necho Generating traffic...
        '''
        fileClient.write(outputstring_a1)
        n=0
        for dst in range(len(sources)):
            dst_ = dst+1
            throughput = float(sources[src][dst])
            # print("throughput between {0} and {1}:".format(str(src_),str(dst_)), throughput)
            # throughput_last = float(sources[src][len(sources)-1])
            throughput_g = throughput / (100) #scale the throughput value to mininet link capacities
            temp1 = ''
            if throughput != 0.0:
                n = n+1
                temp1 = ''
                temp1 += '\n'
                temp1 += 'iperf3 -c '
                temp1 += '10.0.0.{0} '.format(str(dst_))
                if dst_ > 9:   
                    temp1 += '-p {0}0{1} '.format(str(src_),str(dst_))
                else:
                    temp1 += '-p {0}00{1} '.format(str(src_),str(dst_))
                temp1 += '-u -b '+str(format(throughput_g,'.3f'))+'k'
                temp1 += ' -w 256k -t '+str(time_duration)
                if src_ > 9: 
                    temp1 += ' -J --logfile clientOutputs/'+str(nameTM)+'/client_{0}/clientOutput_{1}_to_{2}.json'.format(str(src_),str(src_),str(dst_))
                else:
                    temp1 += ' -J --logfile clientOutputs/'+str(nameTM)+'/client_0{0}/clientOutput_{1}_to_{2}.json'.format(str(src_),str(src_),str(dst_))
                # if n != dst_amounts[src]: #When it is the last command, it does not include &
                temp1 += ' &\n' # & at the end of the line it's for running the process in bkg
                temp1 += 'sleep 0.4'

        #     print(str(sources[src][dst])+' ',end='')
        # print()
            fileClient.write(temp1)
        fileClient.close()
    # print(na)
    for dst in range(len(sources)):
        dst_ = dst+1
        nameNode = str(nameTM)+"/Servers"
        if not os.path.exists(nameNode):
                os.mkdir(nameNode)
                print("Folder created:", nameNode )
        print("******Leaving:", name, "******************")
        if dst_ != 10:
            #SCRIPT FOR COMMANDS TO INITIALIZE SERVERS LISTENING
            if dst_ > 9:
                fileServer = open(str(nameTM)+"/Servers/server_{0}.sh".format(str(dst_)), 'w') 
            else:
                fileServer = open(str(nameTM)+"/Servers/server_0{0}.sh".format(str(dst_)), 'w') 
            outputstring_a2 = ''' #!/bin/bash \necho Initializing server listening...
            '''
            fileServer.write(outputstring_a2)
            # n=0
            for src in range(len(sources)):
                src_ = src+1

                # #SCRIPT FOR COMMANDS TO INITIALIZE SERVERS LISTENING
                # if dst_ > 9:
                #     fileServer = open("Servers/server_{0}.sh".format(str(dst_)), 'w') 
                # else:
                #     fileServer = open("Servers/server_0{0}.sh".format(str(dst_)), 'w') 
                # outputstring_a2 = ''' #!/bin/bash \necho Initializing server listening...
                # '''
                # fileServer.write(outputstring_a2)

                temp2 = ''
                if sources[src][dst] != 0:
                    # n = n+1
                    temp2 = ''
                    temp2 += '\n'
                    temp2 += 'iperf3 -s '
                    if dst_ > 9:   
                        temp2 += '-p {0}0{1} '.format(str(src_),str(dst_))
                    else:
                        temp2 += '-p {0}00{1} '.format(str(src_),str(dst_))
                    temp2 += '-1'
                    if dst_ > 9:
                        temp2 += ' -J --logfile serverOutputs/'+str(nameTM)+'/server_{0}/serverOutput_{1}_to_{2}.json'.format(str(dst_),str(src_),str(dst_))  
                    else:    
                        temp2 += ' -J --logfile serverOutputs/'+str(nameTM)+'/server_0{0}/serverOutput_{1}_to_{2}.json'.format(str(dst_),str(src_),str(dst_))  
                    # if n != dst_amounts[src]: #When it is the last command, it does not include &
                    temp2 += ' &\n' # & at the end of the line it's for running the process in bkg
                    temp2 += 'sleep 0.3'
                fileServer.write(temp2)
            fileServer.close() 


    # print (sources)
    list_loads = []
    
    for src in range(len(sources)):
        src_ = src+1
        for dst in range(len(sources)):
            dst_ = dst+1
            if sources[src][dst]/100 != 0.0: #/100 to scale to mininet and it is in kbps
                list_loads.append(sources[src][dst])

    # print('List loads tm: ',list_loads)

    total = sum(list_loads)
    mean = statistics.mean(list_loads)

    total_load_list.append(total)
    mean_loads_list.append(mean)

    # print('Total load of TM {0}: {1}'.format(name, mean))
    print('Mean load of TM {0}: {1}'.format(name, total))

print('List of mean load for each TM:', mean_loads_list)
print('List of total load for each TM:', total_load_list)


