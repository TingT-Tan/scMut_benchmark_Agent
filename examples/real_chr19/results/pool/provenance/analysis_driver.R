# Fixed adapter 1.0.0. Dispatches registered functions; no generated R expressions.
a <- commandArgs(trailingOnly=TRUE)
stopifnot(length(a)==4)
source(a[1]); op<-a[2];d<-read.delim(a[3],check.names=FALSE,na.strings=c("","NA","None"));out<-a[4]
if(op %in% c("plot_precision_recall","plot_f1")) {
  for (i in seq_along(unique(d$Reference))) {
    ref<-unique(d$Reference)[i]; x<-d[d$Reference==ref,,drop=FALSE]
    dest<-file.path(out,paste0(op,"_reference_",i))
    if(op=="plot_precision_recall") plot_precision_recall(x,ref,dest)
    else plot_f1(x,ref,dest)
  }
} else if(op=="plot_reference_sensitivity") {
  refs<-unique(d$Reference);if(length(refs)!=2) stop("Select exactly two reference IDs")
  x<-d[d$Reference==refs[1],];y<-d[d$Reference==refs[2],]
  z<-merge(x,y,by=c("Sample","Tool"),suffixes=c("_GATK","_Consensus"))
  if(nrow(z)==0) stop("No paired selected references in selected scope")
  long<-z %>% transmute(Sample,Tool,Precision=100*(Precision_Consensus-Precision_GATK),Recall=100*(Sensitivity_Consensus-Sensitivity_GATK),F1=100*(F_measure_Consensus-F_measure_GATK)) %>% pivot_longer(c(Precision,Recall,F1),names_to="Metric",values_to="Delta") %>% filter(is.finite(Delta))
  if(nrow(long)==0) stop("No defined paired deltas")
  summary<-long %>% group_by(Tool,Metric) %>% summarise(N=n(),Median=median(Delta),Q1=quantile(Delta,.25),Q3=quantile(Delta,.75),.groups="drop") %>% mutate(Tool=factor(Tool,levels=rev(tool_order)),Metric=factor(Metric,levels=c("Precision","Recall","F1")))
  write.table(summary,file.path(out,"reference_delta_plot_data.tsv"),sep="\t",row.names=FALSE,quote=FALSE)
  attr(summary,'reference_direction')<-paste(refs[2],'minus',refs[1])
  plot_reference_sensitivity(summary,length(unique(long$Sample)),file.path(out,op))
} else if(op=="plot_jaccard") {
  stopifnot(length(unique(d$platform))==1,length(unique(d$level))==1)
  check_tools(c(d$caller_a,d$caller_b))
  tools<-intersect(tool_order,unique(c(d$caller_a,d$caller_b)))
  if(length(tools)<2) stop("At least two callers required")
  mat<-matrix(NA_real_,length(tools),length(tools),dimnames=list(tools,tools))
  for(i in seq_len(nrow(d))) {
    z<-d[d$caller_a==d$caller_a[i] & d$caller_b==d$caller_b[i],,drop=FALSE]
    v<-z$jaccard[is.finite(z$jaccard)]
    mat[d$caller_a[i],d$caller_b[i]]<-mat[d$caller_b[i],d$caller_a[i]]<-if(length(v)) mean(v) else NA_real_
  }
  # Diagonal left undefined: saved pair tables contain no self comparisons.
  plot_jaccard(mat,file.path(out,op),"Mean caller concordance")
} else stop("Unregistered plotting operation")
